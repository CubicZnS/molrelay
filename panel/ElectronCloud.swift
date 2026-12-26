import AppKit
import WebKit

struct CubeResults {
    static let names = ["density.cube", "homo.cube", "lumo.cube",
                        "alpha_homo.cube", "alpha_lumo.cube", "beta_homo.cube", "beta_lumo.cube"]
    let folder: URL
    let files: [[String: Any]]

    static func valid(_ id: String) -> Bool {
        id.count == 32 && id.allSatisfy { $0.isASCII && $0.isHexDigit }
    }

    private static func size(_ url: URL) -> Int? {
        guard let info = try? url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey]),
              info.isRegularFile == true, info.isSymbolicLink != true else { return nil }
        return info.fileSize
    }

    init?(_ folder: URL, id: String) {
        func record(_ name: String) -> [String: Any]? {
            let url = folder.appendingPathComponent(name)
            guard let bytes = Self.size(url), bytes <= 2_000_000,
                  let data = try? Data(contentsOf: url) else { return nil }
            return (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
        }
        guard Self.valid(id), record("provenance.json")?["id"] as? String == id,
              let entries = record("electronic.json")?["files"] as? [String: [String: Any]] else { return nil }
        self.folder = folder
        files = Self.names.compactMap { name -> [String: Any]? in
            guard let meta = entries[name], let bytes = Self.size(folder.appendingPathComponent(name)),
                  bytes > 0, bytes == meta["bytes"] as? Int else { return nil }
            return ["name": name, "review": meta["ok"] as? Bool != true, "large": bytes > 64 * 1024 * 1024]
        }
        if files.isEmpty { return nil }
    }

    static func find(_ id: String) -> CubeResults? {
        guard valid(id) else { return nil }
        if let saved = UserDefaults.standard.url(forKey: "cubeFolder." + id),
           let found = CubeResults(saved, id: id) { return found }
        for location in [FileManager.SearchPathDirectory.downloadsDirectory, .desktopDirectory] {
            if let base = FileManager.default.urls(for: location, in: .userDomainMask).first,
               let found = CubeResults(base.appendingPathComponent("MolRelay-" + id), id: id) { return found }
        }
        return nil
    }

    func read(_ name: String) -> String? {
        guard files.contains(where: { $0["name"] as? String == name && $0["large"] as? Bool == false }),
              let data = try? Data(contentsOf: folder.appendingPathComponent(name)),
              data.count <= 64 * 1024 * 1024 else { return nil }
        return String(data: data, encoding: .utf8)
    }
}

// No operator handlers, shared website data or access to the calculation directory.
final class ElectronCloud: NSObject, WKNavigationDelegate, NSWindowDelegate {
    private let window: NSWindow
    private var web: WKWebView!
    private let page: URL
    private let name: String
    private var text: String?
    private var completion: ((String?) -> Void)?

    init(resources: URL, title: String, name: String, text: String, completion: @escaping (String?) -> Void) {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1280, height: 800)
        let rect = NSRect(x: 0, y: 0, width: min(1380, screen.width - 60), height: min(900, screen.height - 80))
        web = WKWebView(frame: rect, configuration: config)
        window = NSWindow(contentRect: rect, styleMask: [.titled, .closable, .resizable, .miniaturizable],
                          backing: .buffered, defer: false)
        page = resources.appendingPathComponent("electron-cloud/index.html")
        self.name = name
        self.text = text
        self.completion = completion
        super.init()
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.title = title
        window.contentView = web
        window.center()
        web.navigationDelegate = self
        web.loadFileURL(page, allowingReadAccessTo: page.deletingLastPathComponent())
        DispatchQueue.main.asyncAfter(deadline: .now() + 45) { [weak self] in self?.finish("Viewer timeout") }
    }

    func close() { window.close() }

    func windowWillClose(_ notification: Notification) {
        guard let web else { return }
        web.stopLoading()
        window.contentView = nil
        web.navigationDelegate = nil
        self.web = nil
    }

    private func finish(_ error: String?) {
        guard let done = completion else { return }
        completion = nil
        text = nil
        if error == nil { window.makeKeyAndOrderFront(nil) } else { close() }
        done(error)
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(action.request.url?.standardizedFileURL == page.standardizedFileURL ? .allow : .cancel)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard let text else { return }
        self.text = nil
        web.callAsyncJavaScript("""
            try {
              await window.__APP.openMolRelayCube(new File([data], name, {type:"text/plain"}));
              return "";
            } catch (e) { return String(e.message || e); }
            """, arguments: ["data": text, "name": name], in: nil, in: .page) { [weak self] result in
            switch result {
            case .success(let value):
                let message = value as? String ?? "Invalid viewer response"
                self?.finish(message.isEmpty ? nil : message)
            case .failure(let error): self?.finish(error.localizedDescription)
            }
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        finish(error.localizedDescription)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { finish("WebKit stopped") }
}
