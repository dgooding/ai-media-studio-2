import Cocoa
import Darwin
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate, WKScriptMessageHandler {
    private var window: NSWindow!
    private var webView: WKWebView!
    private var backendProcess: Process?
    private var setupProcess: Process?
    private var logHandle: FileHandle?
    private var activePort: UInt16 = 7860
    private var downloadDestinations: [ObjectIdentifier: URL] = [:]
    private var isShuttingDown = false
    private var sigTermSource: DispatchSourceSignal?
    private var sigIntSource: DispatchSourceSignal?

    private let studioHome: URL = AppDelegate.resolveStudioHome()
    private let usingExistingDevCheckout: Bool = {
        if let env = ProcessInfo.processInfo.environment["AI_MEDIA_STUDIO_HOME"], !env.isEmpty {
            return false
        }
        let devPython = "/Users/aiserver/ai-media-studio/.venv/bin/python"
        return FileManager.default.isExecutableFile(atPath: devPython)
    }()

    private static func resolveStudioHome() -> URL {
        let fm = FileManager.default
        if let env = ProcessInfo.processInfo.environment["AI_MEDIA_STUDIO_HOME"], !env.isEmpty {
            return URL(fileURLWithPath: env, isDirectory: true)
        }
        let devDir = URL(fileURLWithPath: "/Users/aiserver/ai-media-studio", isDirectory: true)
        if fm.isExecutableFile(atPath: devDir.appendingPathComponent(".venv/bin/python").path) {
            return devDir
        }
        let appSupport = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Library/Application Support", isDirectory: true)
        return appSupport.appendingPathComponent("AI Media Studio", isDirectory: true)
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.appearance = NSAppearance(named: .darkAqua)
        installSignalHandlers()
        buildMenuBar()
        buildWindow()
        showSplash(title: "AI Media Studio", subtitle: "Preparing local workspace…")
        bootstrapAndLaunch()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }

    func applicationWillTerminate(_ notification: Notification) {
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
        window.backgroundColor = NSColor(srgbRed: 0x0D / 255.0, green: 0x0D / 255.0, blue: 0x0F / 255.0, alpha: 1.0)
        window.appearance = NSAppearance(named: .darkAqua)
        window.titlebarAppearsTransparent = false
        window.contentView = webView
        window.center()
        window.setFrameAutosaveName("AIMediaStudioMainWindow")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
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

    @objc private func checkForUpdates() {
        webView.evaluateJavaScript("window.triggerStudioUpdate && window.triggerStudioUpdate()", completionHandler: nil)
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

    // MARK: - Splash / Error Views

    private func showSplash(title: String, subtitle: String, showRetry: Bool = false) {
        let escapedTitle = escapeHTML(title)
        let escapedSub = escapeHTML(subtitle)
        let retryHTML = showRetry
            ? "<button class=\"btn\" onclick=\"window.webkit.messageHandlers.studioHost.postMessage('retry')\">Retry</button>"
            : "<div class=\"bar\"><div class=\"fill\"></div></div>"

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
            width: 420px; max-width: 90vw; padding: 28px; border: 1px solid #27272D; background: #141417;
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
          .bar { width: 100%; height: 2px; background: #27272D; overflow: hidden; }
          .fill { width: 38%; height: 100%; background: #E05A2B; animation: slide 1.1s linear infinite; }
          @keyframes slide { 0% { transform: translateX(-100%); } 100% { transform: translateX(320%); } }
          .btn {
            align-self: flex-start; height: 32px; padding: 0 14px; border: 1px solid #F3F3F5;
            border-radius: 2px; background: #F3F3F5; color: #0D0D0F; font-size: 12px; font-weight: 600; cursor: pointer;
          }
        </style>
        </head>
        <body>
          <div class="box">
            <div class="mark">MLX</div>
            <h1>\(escapedTitle)</h1>
            <p id="sub">\(escapedSub)</p>
            \(retryHTML)
          </div>
        </body>
        </html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    private func updateSplashSubtitle(_ text: String) {
        let escaped = text
            .replacingOccurrences(of: "\\", with: "\\\\")
            .replacingOccurrences(of: "'", with: "\\'")
            .replacingOccurrences(of: "\n", with: " ")
            .replacingOccurrences(of: "\r", with: "")
        DispatchQueue.main.async {
            self.webView.evaluateJavaScript("var el=document.getElementById('sub'); if(el) el.textContent='\(escaped)';", completionHandler: nil)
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
        if message.name == "studioHost", (message.body as? String) == "retry" {
            showSplash(title: "AI Media Studio", subtitle: "Retrying local setup…")
            bootstrapAndLaunch()
        }
    }

    // MARK: - Portable Source Sync & First-Run Setup

    private func bootstrapAndLaunch() {
        stopProcesses()
        DispatchQueue.global(qos: .userInitiated).async {
            if !self.usingExistingDevCheckout {
                self.syncBundledStudioSource()
            }

            let needsSetup = self.enginesNeedSetup()
            if needsSetup {
                DispatchQueue.main.async {
                    self.showSplash(
                        title: "First-Time Setup",
                        subtitle: "Installing local MLX engines (one-time, no models downloaded yet)…"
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

    private func syncBundledStudioSource() {
        let fm = FileManager.default
        guard let bundled = Bundle.main.resourceURL?.appendingPathComponent("studio", isDirectory: true),
              fm.fileExists(atPath: bundled.path) else {
            return
        }

        try? fm.createDirectory(at: studioHome, withIntermediateDirectories: true)

        let replaceItems = ["backend.py", "mcp_server.py", "setup.sh", "web", "studio_core", "macos_app"]
        for name in replaceItems {
            let src = bundled.appendingPathComponent(name)
            let dst = studioHome.appendingPathComponent(name)
            guard fm.fileExists(atPath: src.path) else { continue }
            try? fm.removeItem(at: dst)
            try? fm.copyItem(at: src, to: dst)
        }

        // Preserve user's custom models in models.json if it already exists
        let modelsSrc = bundled.appendingPathComponent("models.json")
        let modelsDst = studioHome.appendingPathComponent("models.json")
        if fm.fileExists(atPath: modelsSrc.path) && !fm.fileExists(atPath: modelsDst.path) {
            try? fm.copyItem(at: modelsSrc, to: modelsDst)
        }

        let setupScript = studioHome.appendingPathComponent("setup.sh").path
        try? fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: setupScript)
    }

    private func enginesNeedSetup() -> Bool {
        let fm = FileManager.default
        let studioPy = studioHome.appendingPathComponent(".venv/bin/python").path
        let mlxgen = studioHome.appendingPathComponent(".venv-mlxgen/bin/mlxgen").path
        let ltxBin = studioHome.appendingPathComponent("engines/ltx-2-mlx/.venv/bin/ltx-2-mlx").path
        return !(fm.isExecutableFile(atPath: studioPy)
            && fm.isExecutableFile(atPath: mlxgen)
            && fm.isExecutableFile(atPath: ltxBin))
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
        fm.createFile(atPath: logURL.path, contents: nil)
        let logFile = try? FileHandle(forWritingTo: logURL)

        let pipe = Pipe()
        pipe.fileHandleForReading.readabilityHandler = { [weak self] fh in
            let data = fh.availableData
            guard !data.isEmpty else { return }
            logFile?.write(data)
            if let str = String(data: data, encoding: .utf8) {
                let lastLine = str.split(whereSeparator: { $0.isNewline }).last.map(String.init)?.trimmingCharacters(in: .whitespaces)
                if let line = lastLine, !line.isEmpty {
                    self?.updateSplashSubtitle(line)
                }
            }
        }

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/bin/bash")
        proc.arguments = [setupURL.path]
        proc.currentDirectoryURL = studioHome
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "\(NSHomeDirectory())/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        proc.environment = env
        proc.standardOutput = pipe
        proc.standardError = pipe

        do {
            try proc.run()
            setupProcess = proc
            proc.waitUntilExit()
        } catch {
            pipe.fileHandleForReading.readabilityHandler = nil
            try? logFile?.close()
            DispatchQueue.main.async {
                self.showSplash(
                    title: "First-Time Setup Failed",
                    subtitle: error.localizedDescription,
                    showRetry: true
                )
            }
            return false
        }

        pipe.fileHandleForReading.readabilityHandler = nil
        setupProcess = nil
        try? logFile?.close()

        if proc.terminationStatus != 0 {
            let tail = (try? String(contentsOf: logURL, encoding: .utf8))?
                .split(whereSeparator: { $0.isNewline })
                .suffix(3)
                .joined(separator: " | ") ?? "Check \(logURL.path)"
            DispatchQueue.main.async {
                self.showSplash(
                    title: "First-Time Setup Failed",
                    subtitle: "\(tail) (log: \(logURL.path))",
                    showRetry: true
                )
            }
            return false
        }
        return true
    }

    // MARK: - Backend Process Lifecycle

    private func selectPort() -> UInt16 {
        if canBindLocalPort(7860) { return 7860 }
        return findFreeLocalPort() ?? 7860
    }

    private func canBindLocalPort(_ port: UInt16) -> Bool {
        let fd = Darwin.socket(AF_INET, SOCK_STREAM, 0)
        if fd < 0 { return false }
        defer { Darwin.close(fd) }

        var yes: Int32 = 1
        Darwin.setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, socklen_t(MemoryLayout<Int32>.size))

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
        activePort = port

        let outputsDir = studioHome.appendingPathComponent("outputs", isDirectory: true)
        try? FileManager.default.createDirectory(at: outputsDir, withIntermediateDirectories: true)
        let logURL = outputsDir.appendingPathComponent("studio_app.log")
        if !FileManager.default.fileExists(atPath: logURL.path) {
            FileManager.default.createFile(atPath: logURL.path, contents: nil)
        }
        let handle = try? FileHandle(forWritingTo: logURL)
        handle?.seekToEndOfFile()
        logHandle = handle

        let proc = Process()
        proc.executableURL = pythonURL
        proc.arguments = ["-m", "uvicorn", "backend:app", "--host", "127.0.0.1", "--port", String(port)]
        proc.currentDirectoryURL = studioHome

        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "\(NSHomeDirectory())/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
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

        do {
            try proc.run()
            backendProcess = proc
        } catch {
            showSplash(
                title: "Failed to Start Engine",
                subtitle: error.localizedDescription,
                showRetry: true
            )
            return
        }

        pollUntilReady(port: port, attemptsLeft: 100)
    }

    private func pollUntilReady(port: UInt16, attemptsLeft: Int) {
        if isShuttingDown { return }
        guard let statusURL = URL(string: "http://127.0.0.1:\(port)/api/status"),
              let appURL = URL(string: "http://127.0.0.1:\(port)/") else {
            return
        }

        if let proc = backendProcess, !proc.isRunning {
            DispatchQueue.main.async {
                self.showSplash(
                    title: "Engine Exited Early",
                    subtitle: "Check \(self.studioHome.appendingPathComponent("outputs/studio_app.log").path) for details.",
                    showRetry: true
                )
            }
            return
        }

        if attemptsLeft <= 0 {
            DispatchQueue.main.async {
                self.showSplash(
                    title: "Startup Timed Out",
                    subtitle: "Local backend did not respond on 127.0.0.1:\(port) within 15 seconds.",
                    showRetry: true
                )
            }
            return
        }

        var req = URLRequest(url: statusURL)
        req.timeoutInterval = 1.0
        req.cachePolicy = .reloadIgnoringLocalCacheData

        URLSession.shared.dataTask(with: req) { [weak self] _, response, _ in
            guard let self = self, !self.isShuttingDown else { return }
            if let http = response as? HTTPURLResponse, http.statusCode == 200 {
                DispatchQueue.main.async {
                    self.webView.load(URLRequest(url: appURL))
                }
            } else {
                DispatchQueue.global(qos: .userInitiated).asyncAfter(deadline: .now() + 0.15) {
                    self.pollUntilReady(port: port, attemptsLeft: attemptsLeft - 1)
                }
            }
        }.resume()
    }

    private func terminateProcess(_ proc: Process?) {
        guard let proc = proc, proc.isRunning else { return }
        let pid = proc.processIdentifier
        Darwin.kill(pid, SIGTERM)
        let deadline = Date().addingTimeInterval(2.0)
        while proc.isRunning && Date() < deadline {
            usleep(50_000)
        }
        if proc.isRunning {
            Darwin.kill(pid, SIGKILL)
            proc.waitUntilExit()
        }
    }

    private func stopProcesses() {
        isShuttingDown = true
        defer {
            try? logHandle?.close()
            logHandle = nil
            isShuttingDown = false
        }
        terminateProcess(setupProcess)
        setupProcess = nil
        terminateProcess(backendProcess)
        backendProcess = nil
    }

    private func installSignalHandlers() {
        signal(SIGTERM, SIG_IGN)
        signal(SIGINT, SIG_IGN)

        let term = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
        term.setEventHandler { [weak self] in
            self?.stopProcesses()
            NSApp.terminate(nil)
        }
        term.resume()
        sigTermSource = term

        let intr = DispatchSource.makeSignalSource(signal: SIGINT, queue: .main)
        intr.setEventHandler { [weak self] in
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
        guard url.scheme == "http",
              let host = url.host?.lowercased(),
              host == "127.0.0.1" || host == "localhost" else {
            return false
        }
        return url.port == Int(activePort)
    }

    func webView(
        _ webView: WKWebView,
        createWebViewWith configuration: WKWebViewConfiguration,
        for navigationAction: WKNavigationAction,
        windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        if let url = navigationAction.request.url, isAllowedLocalURL(url) {
            NSWorkspace.shared.open(url)
        }
        return nil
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

        let cleanName = suggestedFilename.isEmpty ? "studio-output" : suggestedFilename
        let baseURL = downloadsDir.appendingPathComponent(cleanName)
        let destURL = uniqueDestinationURL(for: baseURL)
        downloadDestinations[ObjectIdentifier(download)] = destURL
        completionHandler(destURL)
    }

    func downloadDidFinish(_ download: WKDownload) {
        let key = ObjectIdentifier(download)
        if let dest = downloadDestinations.removeValue(forKey: key) {
            NSWorkspace.shared.activateFileViewerSelecting([dest])
        }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        downloadDestinations.removeValue(forKey: ObjectIdentifier(download))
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
