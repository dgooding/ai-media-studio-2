import Cocoa
import Darwin
import IOKit.pwr_mgt
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate, WKScriptMessageHandler {
    private let stateLock = NSLock()
    private var window: NSWindow!
    private var webView: WKWebView!
    private var backendProcess: Process?
    private var setupProcess: Process?
    private var logHandle: FileHandle?
    private var activePort: UInt16 = 7860
    private var downloadDestinations: [ObjectIdentifier: URL] = [:]
    private var isShuttingDown = false
    private var isDuplicateInstance = false
    private var forceQuitConfirmed = false
    private var hasLoadedApp = false
    private var setupCancelled = false
    private var unexpectedRestartCount = 0
    private var activeLogURL: URL?
    private var sigTermSource: DispatchSourceSignal?
    private var sigIntSource: DispatchSourceSignal?
    private var memoryPressureSource: DispatchSourceMemoryPressure?
    private var sleepAssertionID: IOPMAssertionID = 0
    private var statusPollTimer: Timer?
    private var lastObservedBusy = false

    private let studioHome: URL
    private let usingExistingDevCheckout: Bool

    override init() {
        let resolved = AppDelegate.resolveStudioEnvironment()
        self.studioHome = resolved.home
        self.usingExistingDevCheckout = resolved.isDevCheckout
        super.init()
    }

    private static func resolveStudioEnvironment() -> (home: URL, isDevCheckout: Bool) {
        let fm = FileManager.default
        if let env = ProcessInfo.processInfo.environment["AI_MEDIA_STUDIO_HOME"], !env.isEmpty {
            return (URL(fileURLWithPath: env, isDirectory: true), true)
        }
        if let devPath = Bundle.main.object(forInfoDictionaryKey: "StudioDevCheckoutPath") as? String,
           !devPath.isEmpty {
            let devDir = URL(fileURLWithPath: devPath, isDirectory: true)
            if fm.isExecutableFile(atPath: devDir.appendingPathComponent(".venv/bin/python").path) {
                return (devDir, true)
            }
        }
        let appSupport = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Library/Application Support", isDirectory: true)
        return (appSupport.appendingPathComponent("AI Media Studio", isDirectory: true), false)
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let bundleID = Bundle.main.bundleIdentifier ?? "com.local.aimediastudio"
        let myPID = ProcessInfo.processInfo.processIdentifier
        let others = NSRunningApplication.runningApplications(withBundleIdentifier: bundleID)
            .filter { $0.processIdentifier != myPID }
        if let existing = others.first {
            isDuplicateInstance = true
            if #available(macOS 14.0, *) {
                existing.activate()
            } else {
                existing.activate(options: [.activateIgnoringOtherApps, .activateAllWindows])
            }
            NSApp.terminate(nil)
            return
        }
        NSApp.appearance = NSAppearance(named: .darkAqua)
        installSignalHandlers()
        installSystemHealthMonitors()
        reapOrphanBackend()
        buildMenuBar()
        buildWindow()
        showSplash(title: "AI Media Studio", subtitle: "Preparing local workspace…")
        bootstrapAndLaunch()
        startDockAndSleepMonitor()
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        for url in urls {
            guard url.scheme?.lowercased() == "aimediastudio" else { continue }
            let comps = URLComponents(url: url, resolvingAgainstBaseURL: false)
            let task = comps?.queryItems?.first(where: { $0.name == "task" })?.value ?? ""
            let escaped = task.replacingOccurrences(of: "'", with: "")
            DispatchQueue.main.async {
                self.webView?.evaluateJavaScript(
                    "window.dispatchEvent(new CustomEvent('studio:open-url', { detail: { task: '\(escaped)' } }))",
                    completionHandler: nil
                )
                self.window?.makeKeyAndOrderFront(nil)
            }
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if isDuplicateInstance || forceQuitConfirmed {
            return .terminateNow
        }

        let setupRunning: Bool
        let backendRunning: Bool
        let port: UInt16
        stateLock.lock()
        setupRunning = (setupProcess?.isRunning == true)
        backendRunning = (backendProcess?.isRunning == true)
        port = activePort
        stateLock.unlock()

        if setupRunning {
            let alert = NSAlert()
            alert.messageText = "Setup Is Still Running"
            alert.informativeText = "Quitting now will stop first-time setup. You can resume on next launch."
            alert.alertStyle = .warning
            alert.addButton(withTitle: "Keep Running")
            alert.addButton(withTitle: "Quit Anyway")
            if alert.runModal() == .alertSecondButtonReturn {
                forceQuitConfirmed = true
                return .terminateNow
            }
            return .terminateCancel
        }

        if !backendRunning {
            return .terminateNow
        }

        guard let summaryURL = URL(string: "http://127.0.0.1:\(port)/api/jobs/active-summary") else {
            return .terminateNow
        }
        var req = URLRequest(url: summaryURL)
        req.timeoutInterval = 1.0
        req.cachePolicy = .reloadIgnoringLocalCacheData

        URLSession.shared.dataTask(with: req) { [weak self] data, response, _ in
            DispatchQueue.main.async {
                guard let self = self else {
                    NSApp.reply(toApplicationShouldTerminate: true)
                    return
                }
                guard let http = response as? HTTPURLResponse,
                      http.statusCode == 200,
                      let data = data,
                      let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                      (json["busy"] as? Bool) == true else {
                    NSApp.reply(toApplicationShouldTerminate: true)
                    return
                }

                let activeDict = json["active_job"] as? [String: Any]
                let jobLabel = (activeDict?["label"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
                let queueCount = json["queue_count"] as? Int ?? 0

                var details = "A local job is currently running."
                if let jobLabel = jobLabel, !jobLabel.isEmpty {
                    details = "\"\(jobLabel)\" is currently running."
                }
                if queueCount > 0 {
                    details += " (\(queueCount) queued \(queueCount == 1 ? "job" : "jobs") will also be cancelled.)"
                }

                let alert = NSAlert()
                alert.messageText = "A Job Is Still Running"
                alert.informativeText = "\(details) Stop it and quit AI Media Studio?"
                alert.alertStyle = .warning
                alert.addButton(withTitle: "Keep Running")
                alert.addButton(withTitle: "Stop & Quit")

                if alert.runModal() != .alertSecondButtonReturn {
                    NSApp.reply(toApplicationShouldTerminate: false)
                    return
                }

                self.forceQuitConfirmed = true
                guard let killURL = URL(string: "http://127.0.0.1:\(port)/api/jobs/kill?clear_queue=true") else {
                    NSApp.reply(toApplicationShouldTerminate: true)
                    return
                }
                var killReq = URLRequest(url: killURL)
                killReq.httpMethod = "POST"
                killReq.timeoutInterval = 0.5
                killReq.setValue("http://127.0.0.1:\(port)", forHTTPHeaderField: "Origin")
                URLSession.shared.dataTask(with: killReq) { _, _, _ in
                    DispatchQueue.main.async {
                        NSApp.reply(toApplicationShouldTerminate: true)
                    }
                }.resume()
            }
        }.resume()

        return .terminateLater
    }

    func applicationWillTerminate(_ notification: Notification) {
        if isDuplicateInstance { return }
        statusPollTimer?.invalidate()
        statusPollTimer = nil
        releaseSleepAssertion()
        clearDockProgress()
        stopProcesses()
    }

    // MARK: - Window & WebView

    private func buildWindow() {
        let config = WKWebViewConfiguration()
        config.preferences.setValue(true, forKey: "developerExtrasEnabled")
        config.userContentController.add(self, name: "studioHost")

        webView = WKWebView(frame: .zero, configuration: config)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = false
        webView.setValue(false, forKey: "drawsBackground")

        let rect = NSRect(x: 0, y: 0, width: 1440, height: 900)
        window = NSWindow(
            contentRect: rect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "AI Media Studio"
        window.minSize = NSSize(width: 960, height: 640)
        window.backgroundColor = NSColor.black
        window.appearance = NSAppearance(named: .darkAqua)
        window.titlebarAppearsTransparent = false
        window.titlebarSeparatorStyle = .line
        window.contentView = webView
        window.center()
        window.setFrameAutosaveName("AIMediaStudioMainWindow")
        clampWindowToVisibleScreens()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private func clampWindowToVisibleScreens() {
        let screens = NSScreen.screens
        guard !screens.isEmpty else { return }
        let frame = window.frame
        let isVisible = screens.contains { $0.visibleFrame.intersects(frame) }
        if !isVisible, let main = NSScreen.main ?? screens.first {
            let vf = main.visibleFrame
            let w = min(frame.width, vf.width)
            let h = min(frame.height, vf.height)
            let x = vf.midX - w / 2
            let y = vf.midY - h / 2
            window.setFrame(NSRect(x: x, y: y, width: w, height: h), display: true)
        }
    }

    private func buildMenuBar() {
        let mainMenu = NSMenu()

        // App menu
        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "About AI Media Studio", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(withTitle: "Check for Updates…", action: #selector(checkForUpdates), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Hide AI Media Studio", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        let hideOthers = appMenu.addItem(withTitle: "Hide Others", action: #selector(NSApplication.hideOtherApplications(_:)), keyEquivalent: "h")
        hideOthers.keyEquivalentModifierMask = [.command, .option]
        appMenu.addItem(withTitle: "Show All", action: #selector(NSApplication.unhideAllApplications(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Quit AI Media Studio", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        mainMenu.addItem(appItem)

        // File menu
        let fileItem = NSMenuItem()
        let fileMenu = NSMenu(title: "File")
        let openOutputsItem = fileMenu.addItem(withTitle: "Open Outputs Folder", action: #selector(openOutputsFolder), keyEquivalent: "o")
        openOutputsItem.keyEquivalentModifierMask = [.command, .shift]
        fileMenu.addItem(withTitle: "View Engine Log", action: #selector(viewEngineLog), keyEquivalent: "")
        fileMenu.addItem(.separator())
        fileMenu.addItem(withTitle: "Restart Local Engine", action: #selector(restartLocalEngine), keyEquivalent: "")
        fileItem.submenu = fileMenu
        mainMenu.addItem(fileItem)

        // Edit menu (enables Cmd+C, Cmd+V paste images, Cmd+X, Cmd+A, Undo/Redo)
        let editItem = NSMenuItem()
        let editMenu = NSMenu(title: "Edit")
        editMenu.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        let redo = editMenu.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "z")
        redo.keyEquivalentModifierMask = [.command, .shift]
        editMenu.addItem(.separator())
        editMenu.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu
        mainMenu.addItem(editItem)

        // View menu
        let viewItem = NSMenuItem()
        let viewMenu = NSMenu(title: "View")
        let easyModeItem = viewMenu.addItem(withTitle: "Switch to Easy Mode", action: #selector(switchToEasyMode), keyEquivalent: "e")
        easyModeItem.keyEquivalentModifierMask = [.command, .shift]
        viewMenu.addItem(withTitle: "Switch to Studio Mode", action: #selector(switchToStudioMode), keyEquivalent: "")
        viewMenu.addItem(withTitle: "Command Palette…", action: #selector(openCommandPalette), keyEquivalent: "k")
        viewMenu.addItem(withTitle: "Toggle Hover Explanations", action: #selector(toggleHoverTips), keyEquivalent: "/")
        viewMenu.addItem(withTitle: "Stop Active Render", action: #selector(stopActiveRenderShortcut), keyEquivalent: ".")
        viewMenu.addItem(.separator())
        viewMenu.addItem(withTitle: "Reload", action: #selector(reloadPage), keyEquivalent: "r")
        viewMenu.addItem(.separator())
        viewMenu.addItem(withTitle: "Actual Size", action: #selector(zoomReset), keyEquivalent: "0")
        viewMenu.addItem(withTitle: "Zoom In", action: #selector(zoomIn), keyEquivalent: "+")
        viewMenu.addItem(withTitle: "Zoom Out", action: #selector(zoomOut), keyEquivalent: "-")
        viewMenu.addItem(.separator())
        let fs = viewMenu.addItem(withTitle: "Toggle Full Screen", action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "f")
        fs.keyEquivalentModifierMask = [.command, .control]
        viewItem.submenu = viewMenu
        mainMenu.addItem(viewItem)

        // Window menu
        let windowItem = NSMenuItem()
        let windowMenu = NSMenu(title: "Window")
        windowMenu.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowMenu.addItem(withTitle: "Zoom", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        windowMenu.addItem(.separator())
        windowMenu.addItem(withTitle: "Close Window", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        windowItem.submenu = windowMenu
        mainMenu.addItem(windowItem)

        NSApp.mainMenu = mainMenu
        NSApp.windowsMenu = windowMenu
    }

    @objc private func reloadPage() {
        webView.reload()
    }

    @objc private func switchToEasyMode() {
        webView.evaluateJavaScript("window.setStudioUiMode && window.setStudioUiMode('simple')", completionHandler: nil)
    }

    @objc private func switchToStudioMode() {
        webView.evaluateJavaScript("window.setStudioUiMode && window.setStudioUiMode('studio')", completionHandler: nil)
    }

    @objc private func openCommandPalette() {
        webView.evaluateJavaScript("window.toggleCommandPalette && window.toggleCommandPalette()", completionHandler: nil)
    }

    @objc private func toggleHoverTips() {
        webView.evaluateJavaScript("window.dispatchEvent(new KeyboardEvent('keydown', { key: '/', metaKey: true, bubbles: true }))", completionHandler: nil)
    }

    @objc private func stopActiveRenderShortcut() {
        webView.evaluateJavaScript("window.killActiveJob && window.killActiveJob(false)", completionHandler: nil)
    }

    @objc private func checkForUpdates() {
        webView.evaluateJavaScript("window.checkForReleaseUpdate ? window.checkForReleaseUpdate() : (window.triggerStudioUpdate && window.triggerStudioUpdate())", completionHandler: nil)
    }

    @objc private func zoomReset() {
        webView.pageZoom = 1.0
    }

    @objc private func zoomIn() {
        webView.pageZoom = min(2.0, webView.pageZoom + 0.1)
    }

    @objc private func zoomOut() {
        webView.pageZoom = max(0.6, webView.pageZoom - 0.1)
    }

    @objc private func openOutputsFolder() {
        let outputsDir = studioHome.appendingPathComponent("outputs", isDirectory: true)
        try? FileManager.default.createDirectory(at: outputsDir, withIntermediateDirectories: true)
        NSWorkspace.shared.open(outputsDir)
    }

    @objc private func viewEngineLog() {
        openActiveLog()
    }

    @objc private func restartLocalEngine() {
        stateLock.lock()
        unexpectedRestartCount = 0
        stateLock.unlock()
        showSplash(title: "AI Media Studio", subtitle: "Restarting local MLX engine…")
        bootstrapAndLaunch()
    }

    private func openActiveLog() {
        let fm = FileManager.default
        let outputsDir = studioHome.appendingPathComponent("outputs", isDirectory: true)
        let preferred: URL? = {
            stateLock.lock()
            defer { stateLock.unlock() }
            return activeLogURL
        }()
        let engineLog = outputsDir.appendingPathComponent("studio_app.log")
        let setupLog = outputsDir.appendingPathComponent("setup.log")
        for candidate in [preferred, engineLog, setupLog].compactMap({ $0 }) {
            if fm.fileExists(atPath: candidate.path) {
                NSWorkspace.shared.open(candidate)
                return
            }
        }
        try? fm.createDirectory(at: outputsDir, withIntermediateDirectories: true)
        NSWorkspace.shared.open(outputsDir)
    }

    private func mergedPathEnvironment() -> String {
        let baseDirs = [
            "\(NSHomeDirectory())/.local/bin",
            "/opt/homebrew/bin",
            "/usr/local/bin",
            "/usr/bin",
            "/bin",
            "/usr/sbin",
            "/sbin",
        ]
        let existing = (ProcessInfo.processInfo.environment["PATH"] ?? "")
            .split(separator: ":")
            .map(String.init)
            .filter { !$0.isEmpty }
        var seen = Set<String>()
        var combined: [String] = []
        for dir in baseDirs + existing {
            if seen.insert(dir).inserted {
                combined.append(dir)
            }
        }
        return combined.joined(separator: ":")
    }

    // MARK: - Splash / Error Views

    private func showSplash(
        title: String,
        subtitle: String,
        showRetry: Bool = false,
        retryLabel: String = "Retry",
        retryAction: String = "retry",
        showOpenLog: Bool = false,
        showCancel: Bool = false,
        progressPercent: Int? = nil
    ) {
        let escapedTitle = escapeHTML(title)
        let escapedSub = escapeHTML(subtitle)
        let escapedRetryLabel = escapeHTML(retryLabel)
        let escapedRetryAction = escapeHTML(retryAction)

        let barHTML: String
        if showRetry {
            barHTML = ""
        } else if let pct = progressPercent {
            let clamped = max(0, min(100, pct))
            barHTML = "<div class=\"bar\"><div id=\"prog-fill\" class=\"fill-det\" style=\"width:\(clamped)%\"></div></div>"
        } else {
            barHTML = "<div class=\"bar\"><div id=\"prog-fill\" class=\"fill\"></div></div>"
        }

        var buttons: [String] = []
        if showRetry {
            buttons.append("<button class=\"btn\" onclick=\"window.webkit.messageHandlers.studioHost.postMessage('\(escapedRetryAction)')\">\(escapedRetryLabel)</button>")
        }
        if showCancel {
            buttons.append("<button class=\"btn btn-sec\" onclick=\"window.webkit.messageHandlers.studioHost.postMessage('cancelSetup')\">Cancel</button>")
        }
        if showOpenLog {
            buttons.append("<button class=\"btn btn-sec\" onclick=\"window.webkit.messageHandlers.studioHost.postMessage('openLog')\">Open Log</button>")
        }
        let actionsHTML = buttons.isEmpty ? "" : "<div class=\"actions\">\(buttons.joined(separator: ""))</div>"

        let html = """
        <!doctype html>
        <html>
        <head>
        <meta charset="utf-8">
        <style>
          html, body {
            margin: 0; height: 100%; background: #0D0D0F; color: #F3F3F5;
            font-family: -apple-system, BlinkMacSystemFont, "Inter", sans-serif;
            display: flex; align-items: center; justify-content: center;
            -webkit-user-select: none;
          }
          .box {
            width: 440px; max-width: 90vw; padding: 28px; border: 1px solid #27272D; background: #141417;
            display: flex; flex-direction: column; gap: 14px;
          }
          .mark {
            width: 34px; height: 34px; background: #F3F3F5; color: #0D0D0F;
            font-family: ui-monospace, Menlo, monospace; font-size: 12px; font-weight: 700;
            display: grid; place-items: center; position: relative;
          }
          .mark::after {
            content: ""; position: absolute; top: 0; right: 0; width: 10px; height: 4px; background: #E05A2B;
          }
          h1 { margin: 0; font-size: 16px; font-weight: 600; letter-spacing: -0.01em; }
          p { margin: 0; font-size: 12px; color: #A0A0AB; font-family: ui-monospace, Menlo, monospace; line-height: 1.5; word-break: break-word; }
          .bar { width: 100%; height: 3px; background: #27272D; overflow: hidden; }
          .fill { width: 38%; height: 100%; background: #E05A2B; animation: slide 1.1s linear infinite; }
          .fill-det { height: 100%; background: #E05A2B; transition: width 0.25s ease; }
          @keyframes slide { 0% { transform: translateX(-100%); } 100% { transform: translateX(320%); } }
          .actions { display: flex; gap: 8px; flex-wrap: wrap; }
          .btn {
            height: 32px; padding: 0 14px; border: 1px solid #F3F3F5;
            border-radius: 2px; background: #F3F3F5; color: #0D0D0F; font-size: 12px; font-weight: 600; cursor: pointer;
          }
          .btn-sec {
            border-color: #3A3A44; background: transparent; color: #D4D4DC;
          }
        </style>
        </head>
        <body>
          <div class="box">
            <div class="mark">MLX</div>
            <h1>\(escapedTitle)</h1>
            <p id="sub">\(escapedSub)</p>
            \(barHTML)
            \(actionsHTML)
          </div>
        </body>
        </html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    private func updateSplashSubtitle(_ text: String, progressPercent: Int? = nil) {
        let escaped = text
            .replacingOccurrences(of: "\\", with: "\\\\")
            .replacingOccurrences(of: "'", with: "\\'")
            .replacingOccurrences(of: "\n", with: " ")
            .replacingOccurrences(of: "\r", with: "")
        DispatchQueue.main.async {
            var js = "var el=document.getElementById('sub'); if(el) el.textContent='\(escaped)';"
            if let pct = progressPercent {
                let clamped = max(0, min(100, pct))
                js += " var pf=document.getElementById('prog-fill'); if(pf){ pf.className='fill-det'; pf.style.width='\(clamped)%'; }"
            }
            self.webView.evaluateJavaScript(js, completionHandler: nil)
        }
    }

    private func escapeHTML(_ text: String) -> String {
        text
            .replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\"", with: "&quot;")
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == "studioHost", let action = message.body as? String else { return }
        switch action {
        case "retry":
            showSplash(title: "AI Media Studio", subtitle: "Retrying local setup…")
            bootstrapAndLaunch()
        case "restartEngine":
            restartLocalEngine()
        case "openLog":
            openActiveLog()
        case "cancelSetup":
            cancelFirstTimeSetup()
        case "theme:light":
            applyNativeAppearance(light: true)
        case "theme:dark":
            applyNativeAppearance(light: false)
        default:
            if action.hasPrefix("share:") {
                let rawPath = String(action.dropFirst("share:".count))
                shareOutputFile(rawPath)
            }
            break
        }
    }

    private func shareOutputFile(_ rawPath: String) {
        let outputsRoot = studioHome.appendingPathComponent("outputs", isDirectory: true).standardizedFileURL.path
        let candidate = URL(fileURLWithPath: rawPath).standardizedFileURL
        guard candidate.path.hasPrefix(outputsRoot + "/"), FileManager.default.fileExists(atPath: candidate.path) else {
            return
        }
        DispatchQueue.main.async {
            guard let contentView = self.window?.contentView else { return }
            let picker = NSSharingServicePicker(items: [candidate])
            let anchor = NSRect(x: contentView.bounds.midX, y: contentView.bounds.midY, width: 1, height: 1)
            picker.show(relativeTo: anchor, of: contentView, preferredEdge: .minY)
        }
    }

    private func acquireSleepAssertion() {
        guard sleepAssertionID == 0 else { return }
        let reason = "AI Media Studio is running a local MLX render" as CFString
        var aid: IOPMAssertionID = 0
        let rc = IOPMAssertionCreateWithName(
            kIOPMAssertionTypePreventUserIdleSystemSleep as CFString,
            IOPMAssertionLevel(kIOPMAssertionLevelOn),
            reason,
            &aid
        )
        if rc == kIOReturnSuccess {
            sleepAssertionID = aid
        }
    }

    private func releaseSleepAssertion() {
        guard sleepAssertionID != 0 else { return }
        IOPMAssertionRelease(sleepAssertionID)
        sleepAssertionID = 0
    }

    private func updateDockProgress(_ percent: Int?) {
        DispatchQueue.main.async {
            guard let pct = percent else {
                self.clearDockProgress()
                return
            }
            let clamped = max(0, min(100, pct))
            let size = NSSize(width: 128, height: 128)
            let img = NSImage(size: size)
            img.lockFocus()
            if let base = NSApp.applicationIconImage {
                base.draw(in: NSRect(origin: .zero, size: size))
            }
            // Crisp 0px Apple Blue progress bar at bottom edge
            let trackRect = NSRect(x: 12, y: 12, width: 104, height: 12)
            NSColor(srgbRed: 0.08, green: 0.08, blue: 0.10, alpha: 0.92).setFill()
            NSBezierPath(rect: trackRect).fill()
            let fillW = max(4, CGFloat(clamped) / 100.0 * (trackRect.width - 4))
            NSColor(srgbRed: 0x0A / 255.0, green: 0x84 / 255.0, blue: 1.0, alpha: 1.0).setFill()
            NSBezierPath(rect: NSRect(x: trackRect.minX + 2, y: trackRect.minY + 2, width: fillW, height: trackRect.height - 4)).fill()
            img.unlockFocus()
            NSApp.dockTile.contentView = NSImageView(image: img)
            NSApp.dockTile.display()
        }
    }

    private func clearDockProgress() {
        DispatchQueue.main.async {
            NSApp.dockTile.contentView = nil
            NSApp.dockTile.display()
        }
    }

    private func notifyBackgroundComplete() {
        guard !NSApp.isActive else { return }
        DispatchQueue.global(qos: .utility).async {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
            p.arguments = ["-e", "display notification \"Your local render is ready.\" with title \"AI Media Studio\""]
            try? p.run()
        }
    }

    private func startDockAndSleepMonitor() {
        statusPollTimer?.invalidate()
        statusPollTimer = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { [weak self] _ in
            guard let self = self else { return }
            self.stateLock.lock()
            let loaded = self.hasLoadedApp
            let port = self.activePort
            let setupActive = (self.setupProcess?.isRunning == true)
            self.stateLock.unlock()

            if setupActive {
                self.acquireSleepAssertion()
                return
            }
            guard loaded, let url = URL(string: "http://127.0.0.1:\(port)/api/jobs/active-summary") else {
                self.releaseSleepAssertion()
                return
            }
            var req = URLRequest(url: url)
            req.timeoutInterval = 0.8
            URLSession.shared.dataTask(with: req) { [weak self] data, resp, _ in
                guard let self = self,
                      let http = resp as? HTTPURLResponse, http.statusCode == 200,
                      let data = data,
                      let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return }
                let busy = (json["busy"] as? Bool) == true
                let active = json["active_job"] as? [String: Any]
                let pct = active?["progress"] as? Int ?? 0
                if busy {
                    self.acquireSleepAssertion()
                    self.updateDockProgress(pct)
                } else {
                    self.releaseSleepAssertion()
                    if self.lastObservedBusy {
                        self.clearDockProgress()
                        self.notifyBackgroundComplete()
                    }
                }
                self.lastObservedBusy = busy
            }.resume()
        }
    }

    private func installSystemHealthMonitors() {
        let mp = DispatchSource.makeMemoryPressureSource(eventMask: [.warning, .critical], queue: .main)
        mp.setEventHandler { [weak self, weak mp] in
            guard let self = self, let mp = mp else { return }
            let level = mp.data.contains(.critical) ? "critical" : "warning"
            self.pushHostPressure(level: level)
        }
        mp.resume()
        memoryPressureSource = mp

        NotificationCenter.default.addObserver(
            forName: ProcessInfo.thermalStateDidChangeNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            self?.pushHostPressure(level: "normal")
        }
    }

    private func pushHostPressure(level: String) {
        let thermalRaw = ProcessInfo.processInfo.thermalState
        let thermal: String
        switch thermalRaw {
        case .nominal: thermal = "nominal"
        case .fair: thermal = "fair"
        case .serious: thermal = "serious"
        case .critical: thermal = "critical"
        @unknown default: thermal = "nominal"
        }
        webView?.evaluateJavaScript(
            "window.dispatchEvent(new CustomEvent('studio:host-pressure', { detail: { level: '\(level)', thermal: '\(thermal)' } }))",
            completionHandler: nil
        )
    }

    private func rotateLogIfNeeded(at logURL: URL, maxBytes: UInt64 = 5_000_000) {
        let fm = FileManager.default
        guard let attrs = try? fm.attributesOfItem(atPath: logURL.path),
              let size = attrs[.size] as? UInt64,
              size > maxBytes else { return }
        for i in stride(from: 3, through: 1, by: -1) {
            let dst = logURL.appendingPathExtension("\(i)")
            let src = (i == 1) ? logURL : logURL.appendingPathExtension("\(i - 1)")
            if fm.fileExists(atPath: src.path) {
                try? fm.removeItem(at: dst)
                try? fm.moveItem(at: src, to: dst)
            }
        }
        fm.createFile(atPath: logURL.path, contents: nil)
    }

    private func reapOrphanBackend() {
        let pidURL = studioHome.appendingPathComponent("outputs/.backend.pid")
        guard let raw = try? String(contentsOf: pidURL, encoding: .utf8),
              let pid = Int32(raw.trimmingCharacters(in: .whitespacesAndNewlines)),
              pid > 1 else { return }
        if Darwin.kill(pid, 0) == 0 {
            Darwin.kill(pid, SIGTERM)
            usleep(200_000)
            if Darwin.kill(pid, 0) == 0 {
                Darwin.kill(pid, SIGKILL)
            }
        }
        try? FileManager.default.removeItem(at: pidURL)
    }

    private func applyNativeAppearance(light: Bool) {
        DispatchQueue.main.async {
            let appearance = NSAppearance(named: light ? .aqua : .darkAqua)
            NSApp.appearance = appearance
            self.window?.appearance = appearance
            self.window?.backgroundColor = light
                ? NSColor(srgbRed: 0xF5 / 255.0, green: 0xF5 / 255.0, blue: 0xF7 / 255.0, alpha: 1.0)
                : NSColor.black
        }
    }

    private func cancelFirstTimeSetup() {
        let proc: Process?
        stateLock.lock()
        setupCancelled = true
        proc = setupProcess
        stateLock.unlock()
        DispatchQueue.global(qos: .userInitiated).async {
            self.terminateProcess(proc)
        }
    }

    // MARK: - Portable Source Sync & First-Run Setup

    private func bootstrapAndLaunch() {
        stopProcesses()
        stateLock.lock()
        hasLoadedApp = false
        setupCancelled = false
        stateLock.unlock()

        DispatchQueue.global(qos: .userInitiated).async {
            if !self.usingExistingDevCheckout {
                let synced = self.syncBundledStudioSource()
                if !synced {
                    return
                }
            }

            let needsSetup = self.enginesNeedSetup()
            if needsSetup {
                DispatchQueue.main.async {
                    self.showSplash(
                        title: "First-Time Setup",
                        subtitle: "Installing core local engine (one-time, ~30 seconds; AI engines install on demand)…",
                        showOpenLog: true,
                        showCancel: true,
                        progressPercent: 10
                    )
                }
                let ok = self.runFirstTimeSetup()
                if !ok { return }
            }

            DispatchQueue.main.async {
                self.showSplash(title: "AI Media Studio", subtitle: "Starting local MLX engine…")
                self.startBackendAndLoad()
            }
        }
    }

    private func syncBundledStudioSource() -> Bool {
        let fm = FileManager.default
        guard let bundled = Bundle.main.resourceURL?.appendingPathComponent("studio", isDirectory: true),
              fm.fileExists(atPath: bundled.path) else {
            DispatchQueue.main.async {
                self.showSplash(
                    title: "App Bundle Incomplete",
                    subtitle: "Bundled studio resources are missing inside AI Media Studio.app. Please re-download or reinstall the DMG.",
                    showRetry: true
                )
            }
            return false
        }

        do {
            try fm.createDirectory(at: studioHome, withIntermediateDirectories: true)
        } catch {
            DispatchQueue.main.async {
                self.showSplash(
                    title: "Workspace Error",
                    subtitle: "Could not create \(self.studioHome.path): \(error.localizedDescription)",
                    showRetry: true
                )
            }
            return false
        }

        let replaceItems = ["backend.py", "mcp_server.py", "setup.sh", "web", "studio_core", "macos_app"]
        for name in replaceItems {
            let src = bundled.appendingPathComponent(name)
            let dst = studioHome.appendingPathComponent(name)
            let tmp = studioHome.appendingPathComponent(".sync_tmp_\(name)")
            guard fm.fileExists(atPath: src.path) else { continue }
            do {
                if fm.fileExists(atPath: tmp.path) {
                    try fm.removeItem(at: tmp)
                }
                try fm.copyItem(at: src, to: tmp)
                if fm.fileExists(atPath: dst.path) {
                    _ = try fm.replaceItemAt(dst, withItemAt: tmp)
                } else {
                    try fm.moveItem(at: tmp, to: dst)
                }
            } catch {
                try? fm.removeItem(at: tmp)
                DispatchQueue.main.async {
                    self.showSplash(
                        title: "Source Sync Failed",
                        subtitle: "Failed updating '\(name)' in \(self.studioHome.path): \(error.localizedDescription)",
                        showRetry: true
                    )
                }
                return false
            }
        }

        // Preserve user's custom models while merging newly bundled catalog entries
        let modelsSrc = bundled.appendingPathComponent("models.json")
        let modelsDst = studioHome.appendingPathComponent("models.json")
        if fm.fileExists(atPath: modelsSrc.path) {
            if !fm.fileExists(atPath: modelsDst.path) {
                do {
                    try fm.copyItem(at: modelsSrc, to: modelsDst)
                } catch {
                    DispatchQueue.main.async {
                        self.showSplash(
                            title: "Catalog Sync Failed",
                            subtitle: "Could not copy models.json: \(error.localizedDescription)",
                            showRetry: true
                        )
                    }
                    return false
                }
            } else {
                mergeModelsCatalog(from: modelsSrc, into: modelsDst)
            }
        }

        let setupScript = studioHome.appendingPathComponent("setup.sh").path
        try? fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: setupScript)
        return true
    }

    private func mergeModelsCatalog(from srcURL: URL, into dstURL: URL) {
        guard let srcData = try? Data(contentsOf: srcURL),
              let dstData = try? Data(contentsOf: dstURL),
              let srcArray = (try? JSONSerialization.jsonObject(with: srcData)) as? [[String: Any]],
              var dstArray = (try? JSONSerialization.jsonObject(with: dstData)) as? [[String: Any]] else {
            return
        }
        var existingIDs = Set(dstArray.compactMap { $0["id"] as? String })
        var changed = false
        for entry in srcArray {
            guard let id = entry["id"] as? String, !existingIDs.contains(id) else { continue }
            dstArray.append(entry)
            existingIDs.insert(id)
            changed = true
        }
        if changed,
           let merged = try? JSONSerialization.data(withJSONObject: dstArray, options: [.prettyPrinted, .sortedKeys]) {
            try? merged.write(to: dstURL, options: .atomic)
        }
    }

    private func enginesNeedSetup() -> Bool {
        let fm = FileManager.default
        let studioPy = studioHome.appendingPathComponent(".venv/bin/python").path
        return !fm.isExecutableFile(atPath: studioPy)
    }

    private func availableDiskBytes() -> Int64? {
        var target = studioHome
        let fm = FileManager.default
        while !fm.fileExists(atPath: target.path) && target.path != "/" {
            target = target.deletingLastPathComponent()
        }
        guard let values = try? target.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey]),
              let avail = values.volumeAvailableCapacityForImportantUsage else {
            return nil
        }
        return avail
    }

    private func parseSetupProgress(from line: String) -> Int? {
        if line.contains("[1/1]") { return 55 }
        if line.contains("[1/4]") { return 25 }
        if line.contains("[2/4]") { return 50 }
        if line.contains("[3/4]") { return 75 }
        if line.contains("[4/4]") { return 92 }
        if line.lowercased().contains("setup complete") { return 100 }
        return nil
    }

    private func runFirstTimeSetup() -> Bool {
        let fm = FileManager.default
        let setupURL = studioHome.appendingPathComponent("setup.sh")
        guard fm.fileExists(atPath: setupURL.path) else {
            DispatchQueue.main.async {
                self.showSplash(
                    title: "Setup Script Missing",
                    subtitle: "Could not find \(setupURL.path).",
                    showRetry: true
                )
            }
            return false
        }

        let outputsDir = studioHome.appendingPathComponent("outputs", isDirectory: true)
        try? fm.createDirectory(at: outputsDir, withIntermediateDirectories: true)
        let logURL = outputsDir.appendingPathComponent("setup.log")
        stateLock.lock()
        activeLogURL = logURL
        stateLock.unlock()

        if let avail = availableDiskBytes(), avail < 1_500_000_000 {
            let gb = String(format: "%.1f", Double(avail) / 1_000_000_000.0)
            DispatchQueue.main.async {
                self.showSplash(
                    title: "Not Enough Disk Space",
                    subtitle: "First-time setup needs at least 1.5 GB free to install core Python runtime (\(gb) GB available).",
                    showRetry: true,
                    showOpenLog: true
                )
            }
            return false
        }

        if !fm.fileExists(atPath: logURL.path) {
            fm.createFile(atPath: logURL.path, contents: nil)
        }
        let logFile = try? FileHandle(forWritingTo: logURL)
        logFile?.seekToEndOfFile()
        let banner = "\n=== Setup started \(ISO8601DateFormatter().string(from: Date())) ===\n"
        if let bannerData = banner.data(using: .utf8) {
            logFile?.write(bannerData)
        }

        let bufferLock = NSLock()
        var pendingLine = ""
        let pipe = Pipe()
        pipe.fileHandleForReading.readabilityHandler = { [weak self] fh in
            let data = fh.availableData
            guard !data.isEmpty else { return }
            logFile?.write(data)
            guard let str = String(data: data, encoding: .utf8) else { return }
            bufferLock.lock()
            let combined = pendingLine + str
            var lines = combined.components(separatedBy: CharacterSet.newlines)
            pendingLine = lines.popLast() ?? ""
            bufferLock.unlock()

            var lastNonEmpty: String?
            var progress: Int?
            for raw in lines {
                let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
                if !trimmed.isEmpty {
                    lastNonEmpty = trimmed
                    if let pct = self?.parseSetupProgress(from: trimmed) {
                        progress = pct
                    }
                }
            }
            if let line = lastNonEmpty {
                self?.updateSplashSubtitle(line, progressPercent: progress)
            }
        }

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/bin/bash")
        proc.arguments = [setupURL.path, "--core"]
        proc.currentDirectoryURL = studioHome
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = mergedPathEnvironment()
        proc.environment = env
        proc.standardOutput = pipe
        proc.standardError = pipe

        do {
            try proc.run()
            stateLock.lock()
            setupProcess = proc
            stateLock.unlock()
            proc.waitUntilExit()
        } catch {
            pipe.fileHandleForReading.readabilityHandler = nil
            try? logFile?.close()
            DispatchQueue.main.async {
                self.showSplash(
                    title: "First-Time Setup Failed",
                    subtitle: error.localizedDescription,
                    showRetry: true,
                    showOpenLog: true
                )
            }
            return false
        }

        pipe.fileHandleForReading.readabilityHandler = nil
        let wasCancelled: Bool = {
            stateLock.lock()
            defer { stateLock.unlock() }
            if setupProcess === proc { setupProcess = nil }
            return setupCancelled
        }()
        try? logFile?.close()

        if wasCancelled {
            DispatchQueue.main.async {
                self.showSplash(
                    title: "Setup Cancelled",
                    subtitle: "First-time setup was stopped. Click Retry to resume anytime.",
                    showRetry: true,
                    showOpenLog: true
                )
            }
            return false
        }

        if proc.terminationStatus != 0 {
            let tail = (try? String(contentsOf: logURL, encoding: .utf8))?
                .split(whereSeparator: { $0.isNewline })
                .suffix(3)
                .joined(separator: " | ") ?? "Check \(logURL.path)"
            DispatchQueue.main.async {
                self.showSplash(
                    title: "First-Time Setup Failed",
                    subtitle: "\(tail) (log: \(logURL.path))",
                    showRetry: true,
                    showOpenLog: true
                )
            }
            return false
        }
        return true
    }

    // MARK: - Backend Process Lifecycle

    private func preferredPortFromConfig() -> UInt16 {
        let cfgURL = studioHome.appendingPathComponent("config.json")
        guard let data = try? Data(contentsOf: cfgURL),
              let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let num = json["port"] as? Int,
              num >= 1024 && num <= 65535 else {
            return 7860
        }
        return UInt16(num)
    }

    private func selectPort() -> UInt16 {
        let preferred = preferredPortFromConfig()
        let upper = min(65535, Int(preferred) + 20)
        for p in Int(preferred)..<upper {
            let candidate = UInt16(p)
            if canBindLocalPort(candidate) { return candidate }
        }
        return findFreeLocalPort() ?? preferred
    }

    private func canBindLocalPort(_ port: UInt16) -> Bool {
        let fd = Darwin.socket(AF_INET, SOCK_STREAM, 0)
        if fd < 0 { return false }
        defer { Darwin.close(fd) }

        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = port.bigEndian
        addr.sin_addr = in_addr(s_addr: inet_addr("127.0.0.1"))

        let rc = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sptr in
                Darwin.bind(fd, sptr, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        return rc == 0
    }

    private func findFreeLocalPort() -> UInt16? {
        let fd = Darwin.socket(AF_INET, SOCK_STREAM, 0)
        if fd < 0 { return nil }
        defer { Darwin.close(fd) }

        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = 0
        addr.sin_addr = in_addr(s_addr: inet_addr("127.0.0.1"))

        let bindRC = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sptr in
                Darwin.bind(fd, sptr, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        if bindRC != 0 { return nil }

        var len = socklen_t(MemoryLayout<sockaddr_in>.size)
        let nameRC = withUnsafeMutablePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sptr in
                Darwin.getsockname(fd, sptr, &len)
            }
        }
        if nameRC != 0 { return nil }
        return UInt16(bigEndian: addr.sin_port)
    }

    private func startBackendAndLoad() {
        let pythonURL = studioHome.appendingPathComponent(".venv/bin/python")
        guard FileManager.default.isExecutableFile(atPath: pythonURL.path) else {
            showSplash(
                title: "Runtime Not Found",
                subtitle: "Missing \(pythonURL.path). Click Retry to run setup.",
                showRetry: true
            )
            return
        }

        let port = selectPort()
        stateLock.lock()
        activePort = port
        stateLock.unlock()

        let outputsDir = studioHome.appendingPathComponent("outputs", isDirectory: true)
        try? FileManager.default.createDirectory(at: outputsDir, withIntermediateDirectories: true)
        let logURL = outputsDir.appendingPathComponent("studio_app.log")
        rotateLogIfNeeded(at: logURL)
        if !FileManager.default.fileExists(atPath: logURL.path) {
            FileManager.default.createFile(atPath: logURL.path, contents: nil)
        }
        let handle = try? FileHandle(forWritingTo: logURL)
        handle?.seekToEndOfFile()
        stateLock.lock()
        activeLogURL = logURL
        logHandle = handle
        stateLock.unlock()

        let proc = Process()
        proc.executableURL = pythonURL
        proc.arguments = ["-m", "uvicorn", "backend:app", "--host", "127.0.0.1", "--port", String(port)]
        proc.currentDirectoryURL = studioHome

        var env = ProcessInfo.processInfo.environment
        env["PATH"] = mergedPathEnvironment()
        env["AI_MEDIA_STUDIO_PORT"] = String(port)
        env["PYTHONUNBUFFERED"] = "1"
        env["HF_HUB_OFFLINE"] = "1"
        env["TRANSFORMERS_OFFLINE"] = "1"
        env["HF_HUB_DISABLE_TELEMETRY"] = "1"
        env["DO_NOT_TRACK"] = "1"
        env["ANONYMIZED_TELEMETRY"] = "False"
        env["DISABLE_TELEMETRY"] = "1"
        env["PYTORCH_NO_TELEMETRY"] = "1"
        env["GRADIO_ANALYTICS_ENABLED"] = "False"
        proc.environment = env

        if let handle = handle {
            proc.standardOutput = handle
            proc.standardError = handle
        }

        proc.terminationHandler = { [weak self] exitedProc in
            guard let self = self else { return }
            let action: String
            self.stateLock.lock()
            let wasCurrent = (self.backendProcess === exitedProc)
            if wasCurrent {
                self.backendProcess = nil
            }
            if !wasCurrent || self.isShuttingDown || !self.hasLoadedApp {
                action = "none"
            } else if self.unexpectedRestartCount < 1 {
                self.unexpectedRestartCount += 1
                self.hasLoadedApp = false
                action = "autorestart"
            } else {
                self.hasLoadedApp = false
                action = "failed"
            }
            self.stateLock.unlock()

            if action == "autorestart" {
                DispatchQueue.main.async {
                    self.showSplash(title: "AI Media Studio", subtitle: "Local engine restarted — reconnecting…")
                    self.startBackendAndLoad()
                }
            } else if action == "failed" {
                DispatchQueue.main.async {
                    self.showSplash(
                        title: "Local Engine Stopped Unexpectedly",
                        subtitle: "The local Python backend exited unexpectedly. Restart the engine or inspect studio_app.log.",
                        showRetry: true,
                        retryLabel: "Restart Engine",
                        retryAction: "restartEngine",
                        showOpenLog: true
                    )
                }
            }
        }

        do {
            try proc.run()
            stateLock.lock()
            backendProcess = proc
            stateLock.unlock()
            let pidURL = outputsDir.appendingPathComponent(".backend.pid")
            try? String(proc.processIdentifier).write(to: pidURL, atomically: true, encoding: .utf8)
        } catch {
            try? handle?.close()
            stateLock.lock()
            if logHandle === handle { logHandle = nil }
            stateLock.unlock()
            showSplash(
                title: "Failed to Start Engine",
                subtitle: error.localizedDescription,
                showRetry: true,
                showOpenLog: true
            )
            return
        }

        pollUntilReady(port: port, deadline: Date().addingTimeInterval(20.0))
    }

    private func pollUntilReady(port: UInt16, deadline: Date) {
        let shuttingDown: Bool
        let currentProc: Process?
        stateLock.lock()
        shuttingDown = isShuttingDown
        currentProc = backendProcess
        stateLock.unlock()
        if shuttingDown { return }

        guard let statusURL = URL(string: "http://127.0.0.1:\(port)/api/status"),
              let appURL = URL(string: "http://127.0.0.1:\(port)/") else {
            return
        }

        if let proc = currentProc, !proc.isRunning {
            DispatchQueue.main.async {
                self.showSplash(
                    title: "Engine Exited Early",
                    subtitle: "Check \(self.studioHome.appendingPathComponent("outputs/studio_app.log").path) for details.",
                    showRetry: true,
                    retryLabel: "Restart Engine",
                    retryAction: "restartEngine",
                    showOpenLog: true
                )
            }
            return
        }

        if Date() >= deadline {
            DispatchQueue.main.async {
                self.showSplash(
                    title: "Startup Timed Out",
                    subtitle: "Local backend did not respond on 127.0.0.1:\(port) within 20 seconds.",
                    showRetry: true,
                    retryLabel: "Restart Engine",
                    retryAction: "restartEngine",
                    showOpenLog: true
                )
            }
            return
        }

        var req = URLRequest(url: statusURL)
        req.timeoutInterval = 1.0
        req.cachePolicy = .reloadIgnoringLocalCacheData

        URLSession.shared.dataTask(with: req) { [weak self] _, response, _ in
            guard let self = self else { return }
            self.stateLock.lock()
            let stopped = self.isShuttingDown
            self.stateLock.unlock()
            if stopped { return }

            if let http = response as? HTTPURLResponse, http.statusCode == 200 {
                self.stateLock.lock()
                self.hasLoadedApp = true
                self.unexpectedRestartCount = 0
                self.stateLock.unlock()
                DispatchQueue.main.async {
                    self.webView.load(URLRequest(url: appURL))
                }
            } else {
                DispatchQueue.global(qos: .userInitiated).asyncAfter(deadline: .now() + 0.15) {
                    self.pollUntilReady(port: port, deadline: deadline)
                }
            }
        }.resume()
    }

    private func terminateProcess(_ proc: Process?) {
        guard let proc = proc, proc.isRunning else { return }
        let pid = proc.processIdentifier
        proc.terminate()
        let deadline = Date().addingTimeInterval(1.0)
        while proc.isRunning && Date() < deadline {
            usleep(25_000)
        }
        if proc.isRunning {
            Darwin.kill(pid, SIGKILL)
            proc.waitUntilExit()
        }
    }

    private func stopProcesses() {
        let setupProc: Process?
        let backProc: Process?
        let handle: FileHandle?
        stateLock.lock()
        isShuttingDown = true
        setupProc = setupProcess
        setupProcess = nil
        backProc = backendProcess
        backendProcess = nil
        handle = logHandle
        logHandle = nil
        stateLock.unlock()

        defer {
            try? handle?.close()
            stateLock.lock()
            isShuttingDown = false
            stateLock.unlock()
        }
        terminateProcess(setupProc)
        terminateProcess(backProc)
    }

    private func installSignalHandlers() {
        signal(SIGTERM, SIG_IGN)
        signal(SIGINT, SIG_IGN)

        let term = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
        term.setEventHandler { [weak self] in
            self?.forceQuitConfirmed = true
            self?.stopProcesses()
            NSApp.terminate(nil)
        }
        term.resume()
        sigTermSource = term

        let intr = DispatchSource.makeSignalSource(signal: SIGINT, queue: .main)
        intr.setEventHandler { [weak self] in
            self?.forceQuitConfirmed = true
            self?.stopProcesses()
            NSApp.terminate(nil)
        }
        intr.resume()
        sigIntSource = intr
    }

    // MARK: - WKUIDelegate (Native File Picker & External Links)

    func webView(
        _ webView: WKWebView,
        runOpenPanelWith parameters: WKOpenPanelParameters,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping ([URL]?) -> Void
    ) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.canChooseFiles = true
        panel.resolvesAliases = true

        panel.beginSheetModal(for: window) { response in
            if response == .OK {
                completionHandler(panel.urls)
            } else {
                completionHandler(nil)
            }
        }
    }

    private func isAllowedLocalURL(_ url: URL?) -> Bool {
        guard let url = url else { return true }
        if url.absoluteString == "about:blank" { return true }
        if url.scheme == "blob" { return true }
        guard url.scheme == "http",
              let host = url.host?.lowercased(),
              host == "127.0.0.1" || host == "localhost" else {
            return false
        }
        stateLock.lock()
        let currentPort = activePort
        stateLock.unlock()
        return url.port == Int(currentPort)
    }

    func webView(
        _ webView: WKWebView,
        createWebViewWith configuration: WKWebViewConfiguration,
        for navigationAction: WKNavigationAction,
        windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        if let url = navigationAction.request.url {
            let isReleaseLink = url.scheme == "https" && url.absoluteString.hasPrefix("https://github.com/dgooding/ai-media-studio-2/releases/")
            if isAllowedLocalURL(url) || isReleaseLink {
                NSWorkspace.shared.open(url)
            }
        }
        return nil
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        stateLock.lock()
        let port = activePort
        stateLock.unlock()
        if let url = URL(string: "http://127.0.0.1:\(port)/") {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
                webView.load(URLRequest(url: url))
            }
        }
    }

    // MARK: - WKNavigationDelegate & WKDownloadDelegate

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationAction: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        if !isAllowedLocalURL(navigationAction.request.url) {
            decisionHandler(.cancel)
            return
        }
        if navigationAction.shouldPerformDownload {
            decisionHandler(.download)
            return
        }
        decisionHandler(.allow)
    }

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationResponse: WKNavigationResponse,
        decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void
    ) {
        if !navigationResponse.canShowMIMEType {
            decisionHandler(.download)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
    }

    func download(
        _ download: WKDownload,
        decideDestinationUsing response: URLResponse,
        suggestedFilename: String,
        completionHandler: @escaping (URL?) -> Void
    ) {
        let downloadsDir = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Downloads", isDirectory: true)
        try? FileManager.default.createDirectory(at: downloadsDir, withIntermediateDirectories: true)

        let rawName = URL(fileURLWithPath: suggestedFilename).lastPathComponent
        let cleanName = (rawName.isEmpty || rawName == "." || rawName == "..") ? "studio-output" : rawName
        let baseURL = downloadsDir.appendingPathComponent(cleanName)
        let destURL = uniqueDestinationURL(for: baseURL)
        stateLock.lock()
        downloadDestinations[ObjectIdentifier(download)] = destURL
        stateLock.unlock()
        completionHandler(destURL)
    }

    func downloadDidFinish(_ download: WKDownload) {
        let key = ObjectIdentifier(download)
        stateLock.lock()
        let dest = downloadDestinations.removeValue(forKey: key)
        stateLock.unlock()
        if let dest = dest {
            DispatchQueue.main.async {
                NSWorkspace.shared.activateFileViewerSelecting([dest])
            }
        }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        let key = ObjectIdentifier(download)
        stateLock.lock()
        downloadDestinations.removeValue(forKey: key)
        stateLock.unlock()
    }

    private func uniqueDestinationURL(for url: URL) -> URL {
        let fm = FileManager.default
        if !fm.fileExists(atPath: url.path) { return url }
        let dir = url.deletingLastPathComponent()
        let stem = url.deletingPathExtension().lastPathComponent
        let ext = url.pathExtension
        var index = 1
        while true {
            let name = ext.isEmpty ? "\(stem) (\(index))" : "\(stem) (\(index)).\(ext)"
            let candidate = dir.appendingPathComponent(name)
            if !fm.fileExists(atPath: candidate.path) { return candidate }
            index += 1
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = AppDelegate()
app.delegate = delegate
app.run()
