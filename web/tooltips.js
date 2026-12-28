/* AI Media Studio — Universal Apple-Glass Hover Explanations (0px sharp corners) */
(function () {
  'use strict';

  const STORAGE_KEY = 'studio_hover_tips';
  const SHOW_DELAY_IDLE = 170;
  const SHOW_DELAY_WARM = 35;
  const HIDE_DELAY = 120;

  let enabled = true;
  try {
    enabled = localStorage.getItem(STORAGE_KEY) !== 'off';
  } catch {
    enabled = true;
  }

  // Layer 1: Exact ID explanations across Easy Mode, Studio Mode, System Popover, Modals & Footer
  const ID_TIPS = {
    // Easy Mode shell & topbar
    'smp-privacy-pill': { title: 'Privacy Status', body: 'Shows whether Offline Lock is active. When green, zero data leaves your Mac unless you explicitly approve a download or check.' },
    'smp-privacy-dot': { title: 'Network Indicator', body: 'Green means fully offline on-device. Blue means one-time or unlocked online access is active.' },
    'smp-gallery-btn': { title: 'My Saved Creations', body: 'Open your private local library of finished photos, videos, and 3D scenes with search, sort, favorites, and ZIP export.' },
    'smp-cmd-btn': { title: 'Command Palette (⌘K)', body: 'Search and jump to any tool, workflow, model, or saved creation from your keyboard.' },
    'studio-cmd-btn': { title: 'Command Palette (⌘K)', body: 'Open instant keyboard search for tabs, tools, models, and saved creations.' },
    'smp-prog-elapsed': { title: 'Elapsed Render Time', body: 'Live clock showing how long the current on-device job has been running.' },
    'smp-fix-view-seg': { title: 'Comparison View', body: 'Switch between the interactive drag Split Curtain and Side-by-Side before/after comparison.' },
    'smp-fix-curtain': { title: 'Before / After Split Curtain', body: 'Drag left or right (or press ← / → arrow keys) to compare the original photo against the fixed version.' },
    'global-drop-overlay': { title: 'Drop Anywhere', body: 'Drop a photo onto any box to jump straight into fixing, 3D conversion, or video animation.' },
    'w3d-source-mode': { title: '3D Source Mode', body: 'Choose Quick Photo (<2s Apple SHARP), 360° Room Builder (walkthrough video or photos on Apple Metal), or Import any .PLY/.SPZ splat.' },
    'w3d-cam-mode': { title: 'Camera Navigation Mode', body: 'Orbit rotates around an object; Walk Inside drops you at eye level (WASD + click-to-teleport); Dollhouse pulls out into a 3D cutaway.' },
    'w3d-exposure': { title: 'Exposure', body: 'Adjust ACES filmic exposure live on the 3D Gaussian Splat viewport.' },
    'w3d-contrast': { title: 'Contrast', body: 'Adjust contrast live on the 3D Gaussian Splat viewport.' },
    'w3d-clean-btn': { title: 'Level Floor & Prune Floaters', body: 'Automatically aligns the room floor plane with RANSAC and removes floating outlier splats.' },
    'w3d-export-spz-btn': { title: 'Export Compressed .SPZ', body: 'Compresses the active .PLY Gaussian Splat into Niantic .SPZ format (~10× smaller file size).' },
    'sys-rt-room360': { title: '360° Room Engine', body: 'Green when Apple Metal Brush and pycolmap/COLMAP SfM are installed for full 360° room reconstruction.' },
    'smp-pic-camera-finish-row': { title: 'True Camera Finish', body: 'Applies a fast 35mm optical calibration (highlight roll-off, neutral Leica/Portra color, subtle lens vignette & midtone grain) and anti-AI documentary prompting.' },
    'smp-theme-btn': { title: 'Switch Appearance', body: 'Toggle between Dark and Light mode. Also updates the native macOS window frame to match.' },
    'open-studio-btn': { title: 'Studio Mode', body: 'Switch to the full workspace with pro sliders, LoRAs, multi-shot scenes, model manager, and logs.', meta: 'Shortcut: ⌘⇧E' },
    'smp-cancel-btn': { title: 'Cancel Job', body: 'Immediately stops the active render or download and frees unified memory.' },
    'smp-ram-warn': { title: 'Unified Memory Alert', body: 'Appears when free Apple Silicon memory runs low. Freeing the local LLM gives renders extra breathing room.' },
    'smp-free-ram-btn': { title: 'Free RAM Now', body: 'Asks the optional local oMLX LLM server to unload idle model weights immediately.' },
    'smp-ram-warn-dismiss': { title: 'Dismiss Notice', body: 'Hides this memory notice for the current session.' },
    'smp-onboarding-card': { title: 'One-Click Starter Setup', body: 'Detects your Mac hardware and helps you download your first commercially cleared offline model.' },
    'smp-onboard-hw': { title: 'Detected Mac Hardware', body: 'Local Apple Silicon chip and unified memory capacity used to pick well-fitting models.' },
    'smp-onboard-dl-btn': { title: 'Download Starter Model', body: 'Installs the recommended offline picture model (and its engine if missing) after checking free disk space.' },
    'smp-onboard-models-btn': { title: 'Browse All Models', body: 'Opens Studio Mode Models tab so you can compare sizes, speeds, RAM fit, and licenses.' },
    'smp-onboard-dismiss': { title: 'Dismiss Card', body: 'Hides the starter card. You can still download helpers inside any task screen.' },
    'smp-badge-fix': { title: 'Readiness · Fix a Photo', body: 'Ready right away using built-in optical enhancement with zero extra downloads required.' },
    'smp-badge-3d': { title: 'Readiness · 3D Photo', body: 'Green when both the Apple SHARP model and ml-sharp runtime are installed locally.' },
    'smp-badge-animate': { title: 'Readiness · Animate Photo', body: 'Green when a local video model and ltx-2-mlx runtime are ready offline.' },
    'smp-badge-picture': { title: 'Readiness · Make a Picture', body: 'Green when a local image model and mlx-gen runtime are ready offline.' },
    'smp-see-all-btn': { title: 'See All Creations', body: 'Open the full saved library with filtering, sorting, favorites, compare, and Finder actions.' },
    'smp-footer': { title: 'AI Media Studio', body: 'Runs 100% locally on Apple Silicon. Press ⌘⇧E anytime to switch between Easy Mode and Studio Mode.' },
    'smp-version-label': { title: 'Installed App Version', body: 'Current version of AI Media Studio running on your Mac.' },
    'smp-back-btn': { title: 'Back to Home', body: 'Return to the 4-card Easy Mode home screen without losing saved creations.' },
    'smp-creations-back': { title: 'Back to Home', body: 'Return to the Easy Mode home screen.' },
    'smp-task-badge': { title: 'Active Easy Mode Task', body: 'Shows which simple workflow you are currently working in.' },

    // Easy Mode: Fix a Photo
    'smp-fix-drop': { title: 'Choose Photo to Fix', body: 'Click to pick a PNG/JPEG/WebP, drag a file here, or paste from your clipboard (⌘V).' },
    'smp-fix-replace': { title: 'Choose Different Photo', body: 'Swap the current photo with another image from your Mac.' },
    'smp-fix-clear': { title: 'Remove Photo', body: 'Clear the selected photo and start fresh.' },
    'smp-fix-go': { title: 'Fix My Photo', body: 'Enhances sharpness, clarity, and detail locally on your Mac using your chosen style.' },
    'smp-fix-save': { title: 'Save Fixed Photo', body: 'Download a copy of the enhanced image.' },
    'smp-fix-reveal': { title: 'Show in Finder', body: 'Open macOS Finder and highlight this exact output file on disk.' },
    'smp-fix-to-3d': { title: 'Turn Into 3D Photo', body: 'Send this fixed photo directly into the 3D Photo creator.' },
    'smp-fix-again': { title: 'Try Another Photo', body: 'Clear the result and select a new photo to enhance.' },

    // Easy Mode: 3D Photo
    'smp-3d-dl-btn': { title: 'Install 3D Helper', body: 'Downloads the Apple SHARP 3D engine (or installs ml-sharp) once for offline 3D photos.' },
    'smp-3d-drop': { title: 'Choose Photo for 3D', body: 'Click, drag & drop, or paste (⌘V) a single photo to turn into an interactive 3D Gaussian splat.' },
    'smp-3d-replace': { title: 'Replace Photo', body: 'Pick a different source image for 3D conversion.' },
    'smp-3d-clear': { title: 'Remove Photo', body: 'Clear the selected source image.' },
    'smp-3d-go': { title: 'Turn Into 3D Photo', body: 'Predicts real 3D depth offline on Apple Silicon so you can tilt and zoom around the scene.' },
    'smp-3d-canvas': { title: 'Interactive 3D Viewport', body: 'Drag to tilt, Shift-drag to pan, scroll to zoom, WASD/Arrows to move, double-click to reset view.' },
    'smp-3d-reset': { title: 'Reset 3D Camera', body: 'Snap the camera angle and zoom back to the starting view.' },
    'smp-3d-export': { title: 'Save as Video (MP4)', body: 'Renders a smooth 72-frame camera fly-through locally and saves an MP4 to My Creations.' },
    'smp-3d-download': { title: 'Download 3D File', body: 'Download the raw .ply Gaussian splat file for external 3D apps.' },
    'smp-3d-reveal': { title: 'Show in Finder', body: 'Reveal the generated 3D .ply file in macOS Finder.' },

    // Easy Mode: Animate Photo
    'smp-anim-dl-btn': { title: 'Install Video Helper', body: 'Downloads a local video model (and ltx-2-mlx if needed) once so animation works offline.' },
    'smp-anim-drop': { title: 'Choose Photo to Animate', body: 'Click, drag & drop, or paste (⌘V) a still photo to turn into a short video clip.' },
    'smp-anim-replace': { title: 'Replace Photo', body: 'Choose a different starting image to animate.' },
    'smp-anim-clear': { title: 'Remove Photo', body: 'Clear the selected photo.' },
    'smp-anim-prompt': { title: 'Movement Description', body: 'Describe how the subject or camera should move in plain English. Tap a preset chip above to autofill.' },
    'smp-anim-audio-row': { title: 'Include Natural Sound', body: 'Generates matching ambient audio automatically alongside the video when supported by the model.' },
    'smp-anim-go': { title: 'Bring Photo to Life', body: 'Renders a short moving video clip right on your Mac with zero cloud uploads.' },
    'smp-anim-save': { title: 'Save Video', body: 'Download a copy of the finished MP4 clip.' },
    'smp-anim-reveal': { title: 'Show in Finder', body: 'Highlight the saved video file in macOS Finder.' },
    'smp-anim-again': { title: 'Make Another', body: 'Hide the current video preview so you can adjust motion and render again.' },

    // Easy Mode: Make a Picture
    'smp-pic-dl-btn': { title: 'Install Picture Helper', body: 'Downloads a commercially cleared local image model (and mlx-gen if needed) for offline use.' },
    'smp-pic-plus-btn': { title: 'Attach Reference Photo', body: 'Pick any photo from your Mac (including HEIC) to remix or generate variations from it.' },
    'easy-plus-btn': { title: 'Attach Media', body: 'Quickly attach a photo, video clip, or .PLY / .SPZ 3D file and route to the right tool automatically.' },
    'img-plus-btn': { title: 'Attach Reference Photo', body: 'Upload a starting reference image for Image-to-Image generation (supports PNG, JPG, WebP, HEIC).' },
    'vid-plus-btn': { title: 'Upload Video or Photo', body: 'Upload a video clip to extend it (+2s) or grab its first/last frame, or pick a starting photo for I2V.' },
    'gallery-import-btn': { title: 'Import Media', body: 'Import any photo (incl. HEIC), video (MP4/MOV/WebM/MKV), or 3D splat (.PLY/.SPZ) into your Gallery.' },
    'smp-import-btn': { title: 'Import to Library', body: 'Add photos, videos, or .PLY / .SPZ 3D scenes straight into My Creations.' },
    'smp-save-look-btn': { title: 'Save Custom Look', body: 'Save your favorite style keywords to My Looks so you can reuse them in one click.' },
    'smp-look-name-input': { title: 'Look Name', body: 'Short friendly label for your reusable style preset (max 48 characters).' },
    'smp-look-style-input': { title: 'Style Keywords', body: 'Lighting, film stock, or artistic keywords appended automatically to your picture prompt.' },
    'smp-look-save-confirm': { title: 'Save Look', body: 'Stores this custom look locally in custom_presets.json.' },
    'smp-look-save-cancel': { title: 'Cancel', body: 'Close the custom look form without saving.' },
    'smp-pic-ref-strength': { title: 'Remix Variation Strength', body: 'Lower values stay close to your previous picture; higher values explore bigger creative changes.' },
    'smp-pic-ref-clear': { title: 'Clear Remix Source', body: 'Stop remixing from the reference picture and generate from text only.' },
    'smp-pic-prompt': { title: 'Picture Description', body: 'Write what you want to see in plain English. If your local LLM is running, it gently polishes the prompt for you.' },
    'smp-pic-go': { title: 'Make My Picture', body: 'Generates a fresh high-resolution image locally on Apple Silicon.' },
    'smp-pic-save': { title: 'Save Picture', body: 'Download a copy of the generated PNG image.' },
    'smp-pic-remix': { title: 'Remix / Variations', body: 'Load this picture as the starting reference so you can iterate and create variations.' },
    'smp-pic-copy-img': { title: 'Copy Image', body: 'Copy the image pixels straight to your macOS clipboard for pasting anywhere.' },
    'smp-pic-copy-prompt': { title: 'Copy Prompt', body: 'Copy the exact prompt used to create this picture.' },
    'smp-pic-reveal': { title: 'Show in Finder', body: 'Highlight this generated PNG file inside macOS Finder.' },
    'smp-pic-again': { title: 'Make Another', body: 'Clear the result preview and jump back to the prompt box.' },
    'smp-pic-to-3d': { title: 'Turn Into 3D Photo', body: 'Send this generated picture straight into the 3D Photo workflow.' },
    'smp-pic-to-anim': { title: 'Bring to Life', body: 'Send this generated picture straight into the Animate Photo workflow.' },

    // Easy Mode: Creations
    'smp-creations-count': { title: 'Matching Creations', body: 'Number of saved items currently matching your active filter and search query.' },
    'smp-creations-search': { title: 'Search Creations', body: 'Filter your library instantly by prompt words, model name, or media type.' },
    'smp-creations-sort': { title: 'Sort Order', body: 'Reorder saved creations by newest, oldest, or largest file size.' },
    'smp-batch-zip-btn': { title: 'Export Selected (ZIP)', body: 'Downloads a ZIP archive containing all checked creations plus .license.json provenance sidecars.' },
    'smp-batch-compare-btn': { title: 'Compare A / B', body: 'Opens a side-by-side comparison modal for the 2 checked creations.' },
    'smp-batch-clear-btn': { title: 'Clear Selection', body: 'Uncheck all selected items.' },

    // Studio Mode topbar
    'topbar-net': { title: 'Offline Lock Indicator', body: 'OFFLINE means all outbound network calls are blocked unless you explicitly confirm once.' },
    'topbar-llm': { title: 'Local oMLX Status', body: 'Shows whether your optional local Qwen LLM/VLM server (127.0.0.1:8000) is online and how much RAM it holds.' },
    'topbar-ram': { title: 'Unified Memory Usage', body: 'Live macOS RAM usage across system, LLM, and render processes. Turns red above 85%.' },
    'topbar-stop-btn': { title: 'Stop Active Render', body: 'Force-stops the running subprocess and frees unified memory immediately.' },
    'open-simple-btn': { title: 'Return to Easy Mode', body: 'Switch back to the clean 4-card Easy Mode anytime.', meta: 'Shortcut: ⌘⇧E' },
    'theme-toggle-btn': { title: 'Toggle Theme', body: 'Switch between Apple Dark and Light appearance across both web UI and native macOS window.' },
    'sys-toggle-btn': { title: 'System Controls', body: 'Offline Lock, Commercial-Only Mode, Hover Tips, engine health, storage dashboard, updates, and diagnostics.' },

    // System Popover
    'sys-machine-short': { title: 'Local Hardware', body: 'Your Mac Apple Silicon chip and total unified memory.' },
    'sys-offline-switch': { title: 'Offline Lock', body: 'When ON, every outbound network request is blocked with HTTP 403 unless you explicitly confirm once.' },
    'sys-llm-model': { title: 'Active Local VLM', body: 'Currently loaded oMLX model for prompt enhancement and photo inspection (optional).' },
    'sys-offload-switch': { title: 'Auto-Offload Large LLM', body: 'Automatically frees huge LLMs (>12 GB) before big renders while keeping small VLMs resident.' },
    'sys-commercial-switch': { title: 'Commercial-Only Mode', body: 'Restricts model selection and render APIs strictly to models marked commercial_ok.' },
    'sys-tips-switch': { title: 'Hover Explanations', body: 'Show or hide these plain-English hover tooltips across the entire app.', meta: 'Shortcut: ⌘/' },
    'sys-quant-seg': { title: 'LTX Default Quantization', body: 'Q4 uses less unified memory (~10 GB). Q8 delivers higher audio+video fidelity (~15 GB).' },
    'sys-rt-mlxgen': { title: 'mlx-gen Runtime', body: 'Local image & SeedVR2 upscaling Python engine. Green means installed and executable.' },
    'sys-rt-ltx': { title: 'ltx-2-mlx Runtime', body: 'Local video + synchronized audio engine. Green means installed and executable.' },
    'sys-rt-sharp': { title: 'ml-sharp 3D Runtime', body: 'Local Apple SHARP 3D Gaussian Splatting engine. Green means installed and executable.' },
    'sys-install-all-btn': { title: 'Install All Engines', body: 'Installs any missing local MLX engines in one step after checking disk space and offline approval.' },
    'sys-storage-summary': { title: 'Storage Breakdown', body: 'Live disk usage across finished outputs, thumbnail cache, Hugging Face models, and free volume space.' },
    'sys-reclaim-btn': { title: 'Reclaim Temp Cache', body: 'Safely deletes disposable thumbnails and unreferenced upload scratch files without touching your creations or models.' },
    'sys-outputs-dir': { title: 'Custom Outputs Folder', body: 'Optional absolute path for saving finished renders (leave blank for default). Restart app to apply.' },
    'sys-hf-home': { title: 'Custom HF Cache (HF_HOME)', body: 'Optional external SSD path for storing large model weights (leave blank for ~/.cache/huggingface). Restart to apply.' },
    'sys-save-paths-btn': { title: 'Save Storage Paths', body: 'Validates and writes custom directory paths to config.json (system folders are blocked).' },
    'sys-app-versions': { title: 'Versions & Commit', body: 'Installed AI Media Studio version, git commit, mlx-gen, and ltx-2-mlx versions.' },
    'sys-release-link': { title: 'Open Release Page', body: 'Open the latest GitHub Release download in your browser.' },
    'sys-release-download-btn': { title: 'Download & Verify Update', body: 'Downloads the release DMG locally, verifies its SHA-256 checksum, and reveals it in Finder.' },
    'sys-easy-mode-btn': { title: 'Switch to Easy Mode', body: 'Return directly to the simplified 4-card Easy Mode interface.' },
    'sys-check-release-btn': { title: 'Check for App Update', body: 'Makes a one-time opt-in check against GitHub Releases for a newer AI Media Studio version.' },
    'sys-update-btn': { title: 'Update App & Engines', body: 'Runs update_app.sh with rollback safety to refresh local engines and packages.' },
    'sys-copy-diag-btn': { title: 'Copy Diagnostics', body: 'Copies a sanitized support bundle (specs, versions, models, scrubbed log tails — zero prompts or tokens).' },
    'sys-audit-btn': { title: 'Offline Self-Audit', body: 'Verifies Offline Lock, HF_HUB_OFFLINE=1, zero telemetry env vars, loopback binding, and config.json mode 0600.' },
    'sys-clean-incomplete-btn': { title: 'Clean Partial Downloads', body: 'Removes stalled *.incomplete blobs from the Hugging Face cache safely while idle.' },
    'sys-export-ws-btn': { title: 'Export Workspace Backup', body: 'Downloads portable JSON of settings, custom presets, favorites, and ratings (zero tokens/secrets).' },
    'lb-share-btn': { title: 'Share via macOS', body: 'Opens the native macOS Share Sheet (AirDrop, Photos, Mail, Messages) inside the desktop app.' },
    'lb-grab-frame-btn': { title: 'Grab Video Frame', body: 'Saves the exact paused video frame as a lossless PNG download.' },
    'sys-open-logs-btn': { title: 'Open Runner Logs', body: 'Expand the live streaming console drawer at the bottom of Studio Mode.' },
    'sys-kill-btn': { title: 'Kill Active Render', body: 'Force-terminates the active job, clears queue, and frees unified memory immediately.' },

    // Studio Mode: Footer & Logs
    'footer-status': { title: 'Engine Status', body: 'Shows whether the local Python/MLX backend is idle or actively rendering.' },
    'footer-queue-badge': { title: 'Render Queue', body: 'Number of jobs waiting to run sequentially behind the current job.' },
    'footer-queue-clear': { title: 'Clear Queue', body: 'Cancel all waiting queued jobs without stopping the active render.' },
    'footer-easy-btn': { title: 'Return to Easy Mode', body: 'Jump straight back to the clean 4-card Easy Mode view.' },
    'logs-toggle-btn': { title: 'Console Drawer', body: 'Show or hide live subprocess logs, progress lines, and error details.' },
    'logs-count-badge': { title: 'Log Line Count', body: 'Total log lines captured in the current session.' },
    'logs-clear-btn': { title: 'Clear Logs', body: 'Wipe the visible console buffer without affecting log files on disk.' },
    'logs-close-btn': { title: 'Hide Logs', body: 'Collapse the bottom console drawer.' },

    // Studio Mode: Image, Video, Scene, 3D, Enhance, Models, Gallery key controls
    'img-rewrite-btn': { title: 'Enhance Prompt Locally', body: 'Uses your local oMLX LLM (or built-in templates) to expand your idea into a rich photographic prompt.' },
    'img-undo-btn': { title: 'Undo Rewrite', body: 'Restore your original prompt before enhancement.' },
    'img-gen-btn': { title: 'Generate Image', body: 'Queue or start a local image render with the selected model, seed, and dimensions.' },
    'img-stop-btn': { title: 'Stop Render', body: 'Abort the active image render and reclaim memory.' },
    'img-rand-seed': { title: 'Random Seed', body: 'Use -1 to pick a fresh random seed every render; enter a fixed number to reproduce results.' },
    'vid-rewrite-btn': { title: 'Enhance Video Prompt', body: 'Expands your description with camera motion, lighting, and optional audio cues locally.' },
    'vid-suggest-motion-btn': { title: 'Suggest Motion from Photo', body: 'Asks the local VLM to inspect your starting frame and propose natural camera/subject movement.' },
    'vid-audio-row': { title: 'Synchronized Audio', body: 'Generate matching 48 kHz stereo audio alongside video on supported LTX models.' },
    'vid-gen-btn': { title: 'Generate Video', body: 'Render a local MP4 clip using your selected model and settings.' },
    'vid-rand-seed': { title: 'Random Seed', body: 'Use -1 for random motion each run, or enter a fixed seed for repeatable takes.' },
    'scn-quick-angles-btn': { title: 'Auto-Plan Angles', body: 'Upload a reference photo to generate multiple coordinated camera-angle shot beats automatically.' },
    'scn-plan-btn': { title: 'Plan Storyboard Beats', body: 'Breaks your scene brief into ordered visual shots locally using oMLX or rule templates.' },
    'scn-gen-beats-btn': { title: 'Generate Beat Images', body: 'Renders keyframe images for every storyboard beat so you can review before video rendering.' },
    'scn-render-btn': { title: 'Render Dynamic Scene', body: 'Renders either a continuous guided take or pairwise cuts stitched seamlessly via bundled ffmpeg.' },
    'scn-add-beat-btn': { title: 'Add Shot Beat', body: 'Append a new empty shot card to your storyboard sequence.' },
    'w3d-gen-btn': { title: 'Generate 3D Scene', body: 'Runs Apple SHARP offline to create a 3D Gaussian splat (.ply) from a single photo.' },
    'w3d-reset-cam-btn': { title: 'Reset View', body: 'Restore the default camera angle and zoom.' },
    'w3d-export-mp4-btn': { title: 'Export Fly-Through MP4', body: 'Captures a 72-frame smooth trajectory asynchronously and encodes an MP4 offline.' },
    'w3d-to-video-btn': { title: 'Send to Video Tab', body: 'Use this scene frame as a starting image for full AI video generation.' },
    'w3d-to-scene-btn': { title: 'Send to Scene Tab', body: 'Add this scene image as a storyboard keyframe.' },
    'w3d-dl-ply-link': { title: 'Download .PLY', body: 'Save the raw 3D Gaussian splat point cloud file.' },
    'enh-diagnose-btn': { title: 'Diagnose Photo', body: 'Inspects sharpness, exposure, and artifacts locally to recommend enhancement settings.' },
    'enh-run-btn': { title: 'Run Enhancement', body: 'Upscales and restores your photo using the selected optical or neural engine.' },
    'enh-vision-btn': { title: 'Auto Vision Prompt', body: 'Uses your local VLM to describe the photo for guided neural re-detailing.' },
    'models-search': { title: 'Search Local Catalog', body: 'Filter models by name, repo ID, family, or license.' },
    'models-rescan-btn': { title: 'Rescan Local Cache', body: 'Re-scans Hugging Face hub cache and local models/ folder with zero network calls.' },
    'hf-scan-toggle': { title: 'Scan Hugging Face Hub', body: 'Opens the explicit opt-in online discovery panel to search for new MLX models.' },
    'open-custom-modal-btn': { title: 'Add Custom Repo / LoRA', body: 'Manually add any Hugging Face owner/repo entry or LoRA file to models.json.' },
    'gallery-search': { title: 'Search Gallery', body: 'Filter saved generations by prompt text, model, or seed.' },
    'gallery-refresh-btn': { title: 'Refresh Gallery', body: 'Reload history.json and thumbnail states from disk.' },

    // Modals
    'cm-save-btn': { title: 'Save to models.json', body: 'Adds this custom repository or LoRA permanently to your local catalog.' },
    'specs-copy-btn': { title: 'Copy Prompt', body: 'Copy this render’s exact prompt to the clipboard.' },
    'specs-use-btn': { title: 'Reuse Prompt', body: 'Load this prompt straight into the active generator tab.' },
    'lb-prev-btn': { title: 'Previous Item', body: 'Jump to the previous creation in this gallery list (←).' },
    'lb-next-btn': { title: 'Next Item', body: 'Jump to the next creation in this gallery list (→).' },
    'lb-zoom-fit': { title: 'Fit to Window', body: 'Scale media neatly to fit the lightbox viewport.' },
    'lb-zoom-100': { title: 'Actual Size (100%)', body: 'Inspect pixels at 1:1 native resolution.' },
    'lb-zoom-out': { title: 'Zoom Out', body: 'Decrease preview zoom.' },
    'lb-zoom-in': { title: 'Zoom In', body: 'Increase preview zoom.' },
    'lb-hq-btn': { title: 'Render HQ Version', body: 'Promote this draft using the same seed at full high quality.' },
    'lb-enh-btn': { title: 'Enhance This Photo', body: 'Open this image in the Enhance tab for upscaling and restoration.' },
    'lb-anim-btn': { title: 'Animate This Photo', body: 'Send this image to the Video tab to bring it to life.' },
    'lb-copy-img': { title: 'Copy Image', body: 'Copy image pixels directly to the clipboard.' },
    'lb-copy-prompt': { title: 'Copy Prompt', body: 'Copy this item’s prompt text.' },
    'lb-reveal-btn': { title: 'Show in Finder', body: 'Reveal this file on disk inside macOS Finder.' },
    'lb-raw-link': { title: 'Open Raw File', body: 'Open the full original media file directly.' },
    'oc-confirm-btn': { title: 'Allow Once', body: 'Permits only this single outbound request. Offline Lock remains enabled right after.' },
    'oc-cancel-btn': { title: 'Keep Offline', body: 'Blocks this request and keeps everything offline.' },
    'hf-token-input': { title: 'Hugging Face Token', body: 'Free read token starting with hf_. Saved locally with owner-only 0600 permissions.' },
    'hf-token-save-btn': { title: 'Save & Continue', body: 'Saves the token securely (0600) and resumes your gated model download.' },
    'hf-token-remove-btn': { title: 'Remove Saved Token', body: 'Deletes the local token file from disk.' }
  };

  const TAB_TIPS = {
    easy: { title: 'Easy Tab', body: 'Quick guided generator inside Studio Mode with automatic model selection.' },
    image: { title: 'Image Tab', body: 'Full text-to-image and image-to-image controls with LoRAs, seeds, batching, and steps.' },
    video: { title: 'Video Tab', body: 'Text-to-video and photo-to-video with optional synchronized 48 kHz audio.' },
    scene: { title: 'Scene Tab', body: 'Multi-shot storyboard planner, beat keyframes, and continuous or cut-stitched video rendering.' },
    world: { title: '3D Tab', body: 'Apple SHARP single-photo 3D Gaussian Splatting viewer and MP4 fly-through exporter.' },
    enhance: { title: 'Enhance Tab', body: 'Super-resolution upscaling, old photo repair, SeedVR2 detail pass, and before/after split slider.' },
    models: { title: 'Models Tab', body: 'Manage local weights, check hardware fit & licenses, discover Hugging Face MLX models.' },
    gallery: { title: 'Gallery Tab', body: 'Full searchable history with render specs, HQ promotion, and quick reuse.' }
  };

  const SMP_GO_TIPS = {
    fix: { title: 'Fix a Photo', body: 'Sharpen, brighten, denoise, and restore blurry or old photos offline. Works immediately with zero downloads.' },
    '3d': { title: 'Make a 3D Photo', body: 'Convert any photo into an interactive 3D Gaussian splat you can tilt, zoom, and export as an MP4 clip.' },
    animate: { title: 'Bring a Photo to Life', body: 'Turn a still photo into a short moving video with optional matching natural sound.' },
    picture: { title: 'Make a Picture', body: 'Describe any scene in plain English or pick a starter idea and style look to generate locally.' }
  };

  function cleanText(s, max = 90) {
    const out = String(s || '').replace(/\s+/g, ' ').trim();
    return out.length > max ? out.slice(0, max - 1) + '…' : out;
  }

  function nearestFieldLabel(el) {
    const sliderRow = el.closest('.slider-row');
    if (sliderRow) {
      const headLbl = sliderRow.querySelector('.slider-head span:first-child');
      if (headLbl) return cleanText(headLbl.textContent, 50);
    }
    const wrap = el.closest('.field-group, div, section, label');
    if (!wrap) return '';
    const lbl = wrap.querySelector('.slider-head span:first-child, .field-label .k, .field-label, .smp-step-label, label');
    return lbl ? cleanText(lbl.textContent, 50) : '';
  }

  // Layer 2 & 3: Smart resolver covering every object in the DOM
  function resolveTip(rawTarget) {
    if (!rawTarget || rawTarget.nodeType !== 1) return null;
    if (rawTarget.closest('#app-hover-tip')) return null;

    let el = rawTarget;

    // 1. Exact ID lookup (walk up briefly to find nearest described ID)
    let walker = el;
    for (let depth = 0; depth < 4 && walker && walker !== document.body; depth++) {
      if (walker.id && ID_TIPS[walker.id]) {
        return { el: walker, tip: ID_TIPS[walker.id] };
      }
      if (walker.dataset) {
        if (walker.dataset.tab && TAB_TIPS[walker.dataset.tab]) {
          return { el: walker, tip: TAB_TIPS[walker.dataset.tab] };
        }
        if (walker.dataset.smpGo && SMP_GO_TIPS[walker.dataset.smpGo]) {
          return { el: walker, tip: SMP_GO_TIPS[walker.dataset.smpGo] };
        }
      }
      walker = walker.parentElement;
    }

    // 2. Dynamic component resolvers
    const modelCard = el.closest('.model-card, .hf-card');
    if (modelCard && el === modelCard) {
      const name = cleanText(modelCard.querySelector('.model-name, .hf-title, strong')?.textContent, 60) || 'AI Model';
      const tags = Array.from(modelCard.querySelectorAll('.tag')).map((t) => cleanText(t.textContent, 24)).slice(0, 4).join(' · ');
      return { el: modelCard, tip: { title: name, body: tags ? `Model entry (${tags}).` : 'Local catalog model entry with hardware fit and license metadata.' } };
    }

    const creationCard = el.closest('.smp-creation-card, .smp-mini-card, .gal-card');
    if (creationCard && !el.closest('button, a, input')) {
      const kind = cleanText(creationCard.querySelector('.smp-mini-kind, .tag')?.textContent, 16) || 'Creation';
      const caption = cleanText(creationCard.querySelector('.smp-creation-title, .smp-mini-title, .gal-prompt')?.textContent, 70);
      return { el: creationCard, tip: { title: `Saved ${kind}`, body: caption ? `"${caption}" — click Open to inspect, download, or reveal in Finder.` : 'Click to inspect this saved local creation.' } };
    }

    if (el.matches('input[type="range"]')) {
      const lbl = nearestFieldLabel(el) || el.getAttribute('aria-label') || 'Slider Control';
      return { el, tip: { title: lbl, body: 'Drag to adjust value precisely. Use arrow keys for fine steps.', meta: `Value: ${el.value} (Range: ${el.min || 0}–${el.max || 100})` } };
    }

    if (el.matches('select')) {
      const lbl = nearestFieldLabel(el) || el.getAttribute('aria-label') || 'Dropdown Menu';
      const cur = el.options && el.selectedIndex >= 0 ? cleanText(el.options[el.selectedIndex].text, 44) : '';
      return { el, tip: { title: lbl, body: 'Click to choose an option from the list.', meta: cur ? `Selected: ${cur}` : '' } };
    }

    const choice = el.closest('.smp-choice, .smp-chip, .smp-look-pill, .engine-btn');
    if (choice) {
      const t = cleanText(choice.querySelector('strong')?.textContent || choice.textContent, 42);
      const d = cleanText(choice.querySelector('span')?.textContent, 110);
      if (choice.classList.contains('smp-look-pill')) {
        return { el: choice, tip: { title: `Custom Look · ${t}`, body: `Applies your saved style: "${cleanText(choice.dataset.lookStyle, 100)}". Click × to delete.` } };
      }
      return { el: choice, tip: { title: t || 'Preset Choice', body: (d && d !== t) ? d : 'Click to select this preset option.' } };
    }

    if (el.matches('.smp-card-sel')) {
      return { el, tip: { title: 'Select Creation', body: 'Check items to export together as a ZIP with license sidecars, or check 2 items to Compare A/B.' } };
    }
    if (el.matches('.smp-fav-btn')) {
      return { el, tip: { title: 'Favorite Toggle', body: 'Star or unstar this creation so you can find it quickly in the ★ Favorites tab.' } };
    }
    if (el.dataset && el.dataset.smpReveal !== undefined) {
      return { el, tip: { title: 'Show in Finder', body: 'Highlight this exact output file inside macOS Finder.' } };
    }
    if (el.dataset && el.dataset.smpGo && SMP_GO_TIPS[el.dataset.smpGo]) {
      return { el, tip: SMP_GO_TIPS[el.dataset.smpGo] };
    }
    if (el.dataset && el.dataset.smpFilter) {
      const map = { all: 'Show every saved photo, video, and 3D scene.', image: 'Show only saved still photos.', video: 'Show only saved video clips.', world_3d: 'Show only interactive 3D scenes.', favorites: 'Show only creations marked with a star ★.' };
      return { el, tip: { title: `Filter · ${cleanText(el.textContent, 24)}`, body: map[el.dataset.smpFilter] || 'Filter saved creations.' } };
    }

    const segBtn = el.closest('.seg button, .easy-mode-btn');
    if (segBtn) {
      const lbl = cleanText(segBtn.textContent, 36);
      const parentLbl = nearestFieldLabel(segBtn);
      return { el: segBtn, tip: { title: parentLbl ? `${parentLbl} · ${lbl}` : lbl, body: 'Click to activate this mode or setting.' } };
    }

    if (el.closest('.smp-drop, .dropzone')) {
      return { el: el.closest('.smp-drop, .dropzone'), tip: { title: 'Image Upload Zone', body: 'Click to browse files, drag & drop an image here, or press ⌘V to paste from clipboard.' } };
    }

    if (el.closest('.chk-row')) {
      const r = el.closest('.chk-row');
      return { el: r, tip: { title: cleanText(r.textContent, 42) || 'Toggle Option', body: 'Click to turn this option on or off.' } };
    }

    // 3. Universal fallback — honor native title, aria-label, placeholder, alt, or context
    let cur = el;
    for (let depth = 0; depth < 3 && cur && cur !== document.body; depth++) {
      const nativeTitle = cur.getAttribute && (cur.getAttribute('data-native-title') || cur.getAttribute('title'));
      if (nativeTitle) {
        return { el: cur, tip: { title: cleanText(cur.textContent, 36) || 'Info', body: cleanText(nativeTitle, 180) } };
      }
      const aria = cur.getAttribute && cur.getAttribute('aria-label');
      if (aria && cur.id !== 'simple-shell' && cur.id !== 'studio-app' && !cur.matches('main, section, .smp-view, .smp-main')) {
        return { el: cur, tip: { title: cleanText(aria, 46), body: cur.placeholder ? cleanText(cur.placeholder, 120) : `Interactive control: ${cleanText(aria, 70)}.` } };
      }
      cur = cur.parentElement;
    }

    if (el.matches('input, textarea')) {
      const lbl = nearestFieldLabel(el) || 'Text Input';
      const ph = el.getAttribute('placeholder');
      return { el, tip: { title: lbl, body: ph ? cleanText(ph, 150) : 'Click to enter text or values.' } };
    }

    if (el.matches('button, a')) {
      const lbl = cleanText(el.textContent, 44) || 'Action Button';
      return { el, tip: { title: lbl, body: el.matches('a[href]') ? 'Click to open or download this item.' : 'Click to perform this action.' } };
    }

    if (el.matches('img')) {
      const alt = cleanText(el.getAttribute('alt'), 60);
      return { el, tip: { title: alt || 'Image Preview', body: 'Generated or selected local image preview.' } };
    }
    if (el.matches('video')) {
      return { el, tip: { title: 'Video Preview', body: 'Use built-in playback controls to play, pause, scrub, or toggle sound.' } };
    }
    if (el.matches('canvas')) {
      return { el, tip: { title: 'Interactive 3D Canvas', body: 'Drag to orbit, scroll to zoom, Shift-drag to pan, double-click to reset view.' } };
    }
    if (el.matches('.tag, .smp-card-badge')) {
      const t = cleanText(el.textContent, 30);
      return { el, tip: { title: `Status · ${t}`, body: 'Indicates the current model license, cache status, resolution, or readiness.' } };
    }
    if (el.matches('.sq-dot')) {
      return { el, tip: { title: 'Status Dot', body: 'Green = ready/online · Blue = active/setup · Red = error or high usage.' } };
    }
    if (el.matches('.ram-meter, .ram-fill')) {
      return { el, tip: { title: 'Memory Meter', body: 'Visual bar showing current Apple Silicon unified memory usage.' } };
    }
    if (el.matches('.smp-dl-track, .smp-dl-fill, .smp-prog-track, .smp-prog-fill, .prog-track, .prog-fill')) {
      return { el, tip: { title: 'Progress Bar', body: 'Shows live determinate completion progress for the current local job or download.' } };
    }

    // Section / container / heading / text catch-all
    const container = el.closest('h1, h2, h3, .smp-step-label, .field-label, .sys-row, .spec-cell, .smp-step, .rail-head, .stage-head, header, footer, p, .smp-card, .smp-result, .modal-card, .lb-card');
    if (container && container !== document.body) {
      if (container.id && ID_TIPS[container.id]) {
        return { el: container, tip: ID_TIPS[container.id] };
      }
      const tag = container.tagName.toLowerCase();
      if (tag === 'h1' || tag === 'h2' || tag === 'h3' || container.classList.contains('smp-step-label') || container.classList.contains('field-label')) {
        return { el: container, tip: { title: cleanText(container.textContent, 48) || 'Section', body: 'Section heading describing the controls or output directly beneath it.' } };
      }
      if (container.classList.contains('spec-cell')) {
        const k = cleanText(container.querySelector('.spec-k')?.textContent, 36) || 'Spec';
        const v = cleanText(container.querySelector('.spec-v')?.textContent, 80);
        return { el: container, tip: { title: k, body: v ? `Recorded value: ${v}` : 'Technical metadata saved with this render.' } };
      }
      if (container.classList.contains('sys-row')) {
        const k = cleanText(container.querySelector('.sys-row-title')?.textContent, 40) || 'System Setting';
        const v = cleanText(container.querySelector('.sys-row-sub')?.textContent, 120);
        return { el: container, tip: { title: k, body: v || 'Local system configuration option.' } };
      }
      if (tag === 'p') {
        return { el: container, tip: { title: 'Helpful Context', body: cleanText(container.textContent, 160) } };
      }
      if (tag === 'header') {
        return { el: container, tip: { title: 'Navigation Bar', body: 'Quick workspace switcher, live privacy/RAM status, appearance toggle, and System Controls.' } };
      }
      if (tag === 'footer') {
        return { el: container, tip: { title: 'Status Bar', body: 'Live local engine status, queue controls, logs drawer, and Easy Mode switch.' } };
      }
      const head = cleanText(container.querySelector('h1, h2, h3, .smp-step-label, .rail-title, .modal-title')?.textContent, 42);
      if (head) {
        return { el: container, tip: { title: head, body: 'Hover any button, slider, dropdown, or card inside this panel for a specific explanation.' } };
      }
    }

    return null;
  }

  // Create tooltip DOM
  const tipEl = document.createElement('div');
  tipEl.id = 'app-hover-tip';
  tipEl.setAttribute('role', 'tooltip');
  tipEl.innerHTML = '<div class="hover-tip-title"></div><div class="hover-tip-body"></div><div class="hover-tip-meta"></div>';
  document.body.appendChild(tipEl);
  const titleEl = tipEl.querySelector('.hover-tip-title');
  const bodyEl = tipEl.querySelector('.hover-tip-body');
  const metaEl = tipEl.querySelector('.hover-tip-meta');

  let currentTarget = null;
  let showTimer = null;
  let hideTimer = null;
  let visible = false;
  let lastX = 0;
  let lastY = 0;

  function suppressNativeTitles(node) {
    let cur = node;
    for (let i = 0; i < 3 && cur && cur.nodeType === 1; i++) {
      if (cur.hasAttribute('title')) {
        const val = cur.getAttribute('title');
        if (val) cur.setAttribute('data-native-title', val);
        cur.removeAttribute('title');
      }
      cur = cur.parentElement;
    }
  }

  function positionTip(anchorEl, pointerX, pointerY) {
    const pad = 10;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const tw = tipEl.offsetWidth || 240;
    const th = tipEl.offsetHeight || 60;
    const rect = anchorEl.getBoundingClientRect();

    let x;
    let y;
    if (rect.width > 340 || rect.height > 180) {
      // Large container: follow pointer cleanly
      x = pointerX + 14;
      y = pointerY + 18;
      if (y + th + pad > vh) y = pointerY - th - 14;
    } else {
      // Control/card: center above anchor, flip below if tight
      x = rect.left + rect.width / 2 - tw / 2;
      y = rect.top - th - 8;
      if (y < pad) y = rect.bottom + 8;
    }

    x = Math.max(pad, Math.min(vw - tw - pad, x));
    y = Math.max(pad, Math.min(vh - th - pad, y));
    tipEl.style.left = `${Math.round(x)}px`;
    tipEl.style.top = `${Math.round(y)}px`;
  }

  function renderTip(resolved) {
    // Stale anchor: the DOM re-rendered before the tip could show. Rendering
    // would clamp a zero-rect tip into the viewport corner (audit 2026-12-28,
    // solo cycle 017). Strict === false keeps behavior where isConnected is
    // unavailable.
    if (!resolved || !resolved.el || resolved.el.isConnected === false) return;
    const { el, tip } = resolved;
    titleEl.textContent = tip.title || '';
    titleEl.style.display = tip.title ? 'block' : 'none';
    bodyEl.textContent = tip.body || '';
    metaEl.textContent = tip.meta || '';
    metaEl.style.display = tip.meta ? 'block' : 'none';
    tipEl.classList.add('is-visible');
    visible = true;
    positionTip(el, lastX, lastY);
  }

  function hideTipNow() {
    clearTimeout(showTimer);
    clearTimeout(hideTimer);
    currentTarget = null;
    visible = false;
    tipEl.classList.remove('is-visible');
  }

  function syncSwitch() {
    const sw = document.getElementById('sys-tips-switch');
    if (sw) {
      sw.classList.toggle('on', enabled);
      sw.setAttribute('aria-pressed', String(enabled));
    }
  }

  function setEnabled(next) {
    enabled = !!next;
    try { localStorage.setItem(STORAGE_KEY, enabled ? 'on' : 'off'); } catch {}
    syncSwitch();
    if (!enabled) hideTipNow();
  }

  document.addEventListener('pointerover', (e) => {
    if (!enabled || e.pointerType === 'touch') return;
    lastX = e.clientX;
    lastY = e.clientY;
    const resolved = resolveTip(e.target);
    if (!resolved) return;
    // Only strip native title attributes once a custom tip actually replaces
    // them. resolveTip's universal fallback reads data-native-title OR title,
    // so resolving first still honors the native text. Suppressing before the
    // resolve permanently destroyed native tooltips for elements whose title
    // sat beyond the fallback's 3-level read window, or that resolved to null
    // (audit 2026-12-28, solo cycle 016).
    suppressNativeTitles(e.target);
    clearTimeout(hideTimer);
    if (resolved.el === currentTarget && visible) {
      return;
    }
    currentTarget = resolved.el;
    clearTimeout(showTimer);
    showTimer = setTimeout(() => {
      // app.js may have re-rendered innerHTML during the hover delay: never
      // render a ghost tip anchored to a detached element (audit 2026-12-28,
      // solo cycle 017).
      if (resolved.el.isConnected === false) { currentTarget = null; return; }
      renderTip(resolved);
    }, visible ? SHOW_DELAY_WARM : SHOW_DELAY_IDLE);
  }, true);

  document.addEventListener('pointermove', (e) => {
    if (!enabled || e.pointerType === 'touch') return;
    lastX = e.clientX;
    lastY = e.clientY;
    if (visible && currentTarget) {
      // Anchor detached by a re-render: drop the ghost tip instead of
      // tracking its zero rect (audit 2026-12-28, solo cycle 017).
      if (currentTarget.isConnected === false) { hideTipNow(); return; }
      const rect = currentTarget.getBoundingClientRect();
      if (rect.width > 340 || rect.height > 180) {
        positionTip(currentTarget, lastX, lastY);
      }
    }
  }, { passive: true, capture: true });

  document.addEventListener('pointerout', (e) => {
    if (!e.relatedTarget) {
      clearTimeout(showTimer);
      hideTimer = setTimeout(hideTipNow, HIDE_DELAY);
    }
  }, true);

  document.addEventListener('mousedown', () => hideTipNow(), true);
  document.addEventListener('scroll', () => { if (visible) hideTipNow(); }, { passive: true, capture: true });

  document.addEventListener('focusin', (e) => {
    if (!enabled) return;
    if (e.target && e.target.matches && e.target.matches(':focus-visible')) {
      const resolved = resolveTip(e.target);
      if (resolved) {
        const r = resolved.el.getBoundingClientRect();
        lastX = r.left + r.width / 2;
        lastY = r.top;
        currentTarget = resolved.el;
        renderTip(resolved);
      }
    }
  }, true);

  document.addEventListener('focusout', () => hideTipNow(), true);

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      hideTipNow();
      return;
    }
    if ((e.metaKey || e.ctrlKey) && e.key === '/') {
      e.preventDefault();
      setEnabled(!enabled);
    }
  });

  // Wire System popover switch
  function initSwitch() {
    syncSwitch();
    const sw = document.getElementById('sys-tips-switch');
    if (sw && !sw.dataset.tipsWired) {
      sw.dataset.tipsWired = '1';
      sw.addEventListener('click', () => setEnabled(!enabled));
    }
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initSwitch);
  } else {
    initSwitch();
  }
})();
