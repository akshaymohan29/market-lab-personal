import Cocoa
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate {
    private var window: NSWindow!
    private var webView: WKWebView!
    private var backend: Process?
    private let dashboardURL = URL(string: "http://127.0.0.1:8810")!

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)

        let configuration = WKWebViewConfiguration()
        webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = self

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1440, height: 950),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Market Lab"
        window.contentView = webView
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        startBackendIfNeeded()
    }

    private var projectRoot: URL {
        // MarketLab.app is expected to sit directly inside the market-lab folder.
        Bundle.main.bundleURL.deletingLastPathComponent()
    }

    private func startBackendIfNeeded() {
        if isBackendAvailable() {
            loadDashboard()
            return
        }

        let python = projectRoot.appendingPathComponent(".venv/bin/python")
        let script = projectRoot.appendingPathComponent("app.py")
        guard FileManager.default.isExecutableFile(atPath: python.path) else {
            showError("Market Lab is not installed yet. Run install.sh in the market-lab folder first.")
            return
        }

        let process = Process()
        process.executableURL = python
        process.arguments = [script.path]
        process.currentDirectoryURL = projectRoot
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        do {
            try process.run()
            backend = process
            waitForBackend(attempts: 60)
        } catch {
            showError("Could not start Market Lab: \(error.localizedDescription)")
        }
    }

    private func isBackendAvailable() -> Bool {
        let semaphore = DispatchSemaphore(value: 0)
        var available = false
        URLSession.shared.dataTask(with: dashboardURL.appendingPathComponent("api/status")) { _, response, _ in
            available = (response as? HTTPURLResponse)?.statusCode == 200
            semaphore.signal()
        }.resume()
        _ = semaphore.wait(timeout: .now() + 0.4)
        return available
    }

    private func waitForBackend(attempts: Int) {
        guard attempts > 0 else {
            showError("Market Lab started but did not respond on port 8810.")
            return
        }
        if isBackendAvailable() {
            loadDashboard()
        } else {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self] in
                self?.waitForBackend(attempts: attempts - 1)
            }
        }
    }

    private func loadDashboard() {
        webView.load(URLRequest(url: dashboardURL))
    }

    private func showError(_ message: String) {
        let alert = NSAlert()
        alert.messageText = "Market Lab"
        alert.informativeText = message
        alert.alertStyle = .warning
        alert.addButton(withTitle: "OK")
        alert.runModal()
    }

    func applicationWillTerminate(_ notification: Notification) {
        if let backend, backend.isRunning {
            backend.terminate()
        }
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()
