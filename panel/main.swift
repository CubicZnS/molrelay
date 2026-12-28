import AppKit
import WebKit
import UniformTypeIdentifiers

final class DrawingView: WKWebView {
    var dropped: ((NSPasteboard) -> Void)?

    override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation {
        sender.draggingPasteboard.types?.contains(.fileURL) == true ? .copy : []
    }
    override func draggingUpdated(_ sender: NSDraggingInfo) -> NSDragOperation {
        draggingEntered(sender)
    }
    override func prepareForDragOperation(_ sender: NSDraggingInfo) -> Bool { true }
    override func performDragOperation(_ sender: NSDraggingInfo) -> Bool {
        dropped?(sender.draggingPasteboard)
        return true
    }
}

// Only the bundled local page may request these actions.
final class Panel: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate {
    private var window: NSWindow!
    private var view: DrawingView!
    private var loading = false
    private var operating = false
    private var activeAction = ""
    private var explainEpoch = 0
    private var explainProcess: Process?
    private var preview: (id: String, submission: String, receipt: String, summary: String)?
    private var batchPreview: (id: String, json: String)?
    private var drawing: (ref: String, draft: [String:Any])?
    private var lastDownload: (id: String, folder: URL)?
    private var cloud: ElectronCloud?
    private var attempts: [String:String] = [:]
    private let resources = Bundle.main.resourceURL!
    private var language: String {
        UserDefaults.standard.string(forKey: "panelLanguage") == "en" ? "en" : "zh"
    }
    private func L(_ zh: String, _ en: String) -> String { language == "en" ? en : zh }

    func applicationDidFinishLaunching(_ notification: Notification) {
        installMenu()

        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        if FileManager.default.fileExists(atPath: resources.appendingPathComponent("electron-cloud/index.html").path) {
            config.userContentController.add(self, name: "cubeFiles")
        }
        config.userContentController.add(self, name: "refresh")
        config.userContentController.add(self, name: "operator")
        config.userContentController.add(self, name: "language")
        config.userContentController.add(self, name: "names")
        config.userContentController.add(self, name: "cancelExplain")
        let initialLanguage = UserDefaults.standard.string(forKey: "panelLanguage") == "en" ? "en" : "zh"
        let storedNames = UserDefaults.standard.dictionary(forKey: "panelProjectNames") as? [String: String] ?? [:]
        let namesData = (try? JSONSerialization.data(withJSONObject: storedNames)) ?? Data("{}".utf8)
        let namesJSON = String(data: namesData, encoding: .utf8) ?? "{}"
        config.userContentController.addUserScript(WKUserScript(source:
            "window.__panelLanguage = \"" + initialLanguage
                + "\"; window.__panelProjectNames = " + namesJSON + ";",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        view = DrawingView(frame: .zero, configuration: config)
        view.registerForDraggedTypes([.fileURL])
        view.dropped = { [weak self] board in
            guard let self, !self.operating else { return }
            self.operating = true
            self.reply("beginDrop", [:])
            self.inspect(DrawingInput.droppedDrawing(board))
        }
        view.navigationDelegate = self
        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1200, height: 800)
        let width = min(1200, screen.width - 60)
        let height = min(810, screen.height - 80)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: width, height: height),
                          styleMask: [.titled, .closable, .resizable, .miniaturizable],
                          backing: .buffered, defer: false)
        window.title = "MolRelay · 2.0"
        window.minSize = NSSize(width: 390, height: 440)
        window.contentView = view
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        let ui = resources.appendingPathComponent("ui")
        view.loadFileURL(ui.appendingPathComponent("index.html"), allowingReadAccessTo: ui)
    }

    private func installMenu() {
        let menu = NSMenu()
        NSApp.mainMenu = menu
        for (name, items) in [
            ("MolRelay", [(L("退出 MolRelay", "Quit MolRelay"), "terminate:", "q")]),
            (L("编辑", "Edit"), [(L("复制", "Copy"), "copy:", "c"), (L("粘贴", "Paste"), "paste:", "v"), (L("全选", "Select All"), "selectAll:", "a")]),
            (L("窗口", "Window"), [(L("最小化", "Minimize"), "performMiniaturize:", "m"), (L("关闭", "Close Window"), "performClose:", "w")])
        ] {
            let group = NSMenu(title: name)
            menu.addItem(withTitle: name, action: nil, keyEquivalent: "").submenu = group
            for (label, action, key) in items {
                if action == "paste:" {
                    let paste = group.addItem(withTitle: label, action: #selector(pasteSelection), keyEquivalent: key)
                    paste.target = self
                } else {
                    group.addItem(withTitle: label, action: Selector(action), keyEquivalent: key)
                }
            }
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let page = resources.appendingPathComponent("ui/index.html")
        let url = action.request.url
        let local = url?.isFileURL == true &&
            url?.resolvingSymlinksInPath().path == page.resolvingSymlinksInPath().path
        decisionHandler(local ? .allow : .cancel)
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame else { return }
        if message.name == "cubeFiles", let id = message.body as? String, CubeResults.valid(id) {
            reply("receiveCubeFiles", ["id": id, "files": CubeResults.find(id)?.files ?? []])
        } else if message.name == "refresh", !loading {
            loading = true
            run("snapshot.py", input: nil) { data in
                self.loading = false
                if let mini = data?["mini"] as? [String:Any], let jobs = mini["jobs"] as? [[String:Any]] {
                    for job in jobs {
                        if let id = job["id"] as? String, let attempt = job["completed_attempt"] as? String {
                            self.attempts[id] = attempt
                        }
                    }
                }
                self.reply("receive", data)
            }
        } else if message.name == "language", let lang = message.body as? String,
                  lang == "en" || lang == "zh" {
            UserDefaults.standard.set(lang, forKey: "panelLanguage")
            installMenu()
        } else if message.name == "names", let update = message.body as? [String: Any],
                  let id = update["id"] as? String, let name = update["name"] as? String,
                  id == "__other__" || (id.count == 32 && id.allSatisfy { $0.isHexDigit }) {
            var names = UserDefaults.standard.dictionary(forKey: "panelProjectNames") as? [String: String] ?? [:]
            let trimmed = name.trimmingCharacters(in: .whitespacesAndNewlines)
            if trimmed.isEmpty { names.removeValue(forKey: id) }
            else { names[id] = String(trimmed.prefix(120)) }
            UserDefaults.standard.set(names, forKey: "panelProjectNames")
        } else if message.name == "operator", !operating,
                  let request = message.body as? [String: Any] {
            operating = true
            activeAction = request["action"] as? String ?? ""
            perform(request)
        } else if message.name == "cancelExplain" {
            cancelExplain()
        }
    }

    private func cancelExplain() {
        let cancellable: Set<String> = ["batchExplain", "jobExplain", "resultFollowup", "resultOpen", "agentPlan"]
        guard operating, cancellable.contains(activeAction) else { return }
        explainEpoch += 1
        let task = explainProcess
        explainProcess = nil
        finish(["cancelled": true])
        guard let task, task.isRunning else { return }
        task.terminate()
        let pid = task.processIdentifier
        DispatchQueue.global().asyncAfter(deadline: .now() + 1.0) {
            if task.isRunning { kill(pid, SIGKILL) }
        }
    }

    private func run(
        _ name: String, input: Data?, limited: Bool = false,
        progress: (([String: Any]) -> Void)? = nil,
        started: ((Process) -> Void)? = nil,
        completion: @escaping ([String: Any]?) -> Void
    ) {
        let script = resources.appendingPathComponent(name)
        DispatchQueue.global(qos: .userInitiated).async {
            let task = Process()
            task.executableURL = FileManager.default.homeDirectoryForCurrentUser
                .appendingPathComponent("Library/Application Support/MolRelay/venv/bin/python")
            task.arguments = ["-IB", script.path]
            let pipe = Pipe()
            let stdin = Pipe()
            task.standardOutput = pipe
            task.standardError = FileHandle.nullDevice
            task.standardInput = stdin
            do {
                try task.run()
                if let started { DispatchQueue.main.async { started(task) } }
                if limited {
                    DispatchQueue.global().asyncAfter(deadline: .now() + 15) {
                        if task.isRunning { task.terminate() }
                    }
                }
                if let input { try stdin.fileHandleForWriting.write(contentsOf: input) }
                try stdin.fileHandleForWriting.close()
                var buffer = Data()
                var result: [String: Any]?
                while true {
                    let data = pipe.fileHandleForReading.availableData
                    if data.isEmpty { break }
                    buffer.append(data)
                    while let newline = buffer.firstIndex(of: 0x0A) {
                        let line = Data(buffer[..<newline])
                        buffer = Data(buffer[buffer.index(after: newline)...])
                        guard let object = try? JSONSerialization.jsonObject(with: line) as? [String: Any] else { continue }
                        if let report = object["progress"] as? [String: Any] {
                            if let progress { DispatchQueue.main.async { progress(report) } }
                        } else {
                            result = object
                        }
                    }
                }
                if !buffer.isEmpty,
                   let object = try? JSONSerialization.jsonObject(with: buffer) as? [String: Any] {
                    if let report = object["progress"] as? [String: Any] {
                        if let progress { DispatchQueue.main.async { progress(report) } }
                    } else {
                        result = object
                    }
                }
                task.waitUntilExit()
                DispatchQueue.main.async { completion(task.terminationStatus == 0 ? result : nil) }
            } catch {
                DispatchQueue.main.async { completion(nil) }
            }
        }
    }

    private func reply(_ function: String, _ value: [String: Any]?) {
        view.callAsyncJavaScript("window[fn](payload)",
            arguments: ["fn": function, "payload": (value as Any?) ?? NSNull()],
            in: nil, in: .page, completionHandler: nil)
    }

    private func finish(_ result: [String: Any]) {
        operating = false
        activeAction = ""
        reply("operatorResult", result)
    }

    private func authorize(_ title: String, id: String) -> String? {
        let prompt = NSAlert()
        prompt.messageText = title
        prompt.informativeText = "Mac mini · " + id + "\n" + L("请输入 Operator 口令。仅用于本次操作。", "Enter the Operator passphrase. It is used for this operation only.")
        let field = NSSecureTextField(frame: NSRect(x: 0, y: 0, width: 340, height: 26))
        field.placeholderString = L("Operator 口令", "Operator passphrase")
        prompt.accessoryView = field
        prompt.window.initialFirstResponder = field
        prompt.addButton(withTitle: title)
        prompt.addButton(withTitle: L("取消", "Cancel")).keyEquivalent = "\u{1b}"
        guard prompt.runModal() == .alertFirstButtonReturn else { return nil }
        return field.stringValue
    }

    @objc private func pasteSelection() {
        let normalPaste = { NSApp.sendAction(#selector(NSText.paste(_:)), to: nil, from: self) }
        guard NSApp.keyWindow === window else {
            _ = normalPaste()
            return
        }
        view.evaluateJavaScript("window.pasteSelection()") { handled, _ in
            if handled as? Bool != true { _ = normalPaste() }
        }
    }

    private func inspect(_ source: [String:String]?, use3D: Bool = false) {
        preview = nil
        drawing = nil
        guard let source else {
            return finish(["error":L("请选择一个 256 KiB 以内的 MOL 或 CDXML，或复制为 SMILES。图片和 CDX 无法导入。", "Choose a MOL or CDXML up to 256 KiB, or copy as SMILES. Images and CDX cannot be imported.")])
        }
        var draft: [String:Any] = source
        draft["use_3d"] = use3D
        let body: [String:Any] = ["action":"structure","draft":draft]
        guard let data = try? JSONSerialization.data(withJSONObject: body) else {
            return finish(["error":L("结构编码错误。", "Structure encoding error.")])
        }
        run("bridge.py", input: data, limited: true) { result in
            guard var result, let model = result["structure"] as? [String:Any],
                  let ref = model["conformer"] as? String else {
                return self.finish(result ?? ["error":self.L("结构解析失败或超时，请改用较小的单分子 MOL。", "Structure parsing failed or timed out. Try a smaller single-molecule MOL.")])
            }
            self.drawing = (ref, draft)
            result["ref"] = ref
            result["source"] = source
            self.finish(result)
        }
    }

    private func perform(_ request: [String: Any]) {
        let action = request["action"] as? String ?? ""
        let cancel = ["cancelled": true]
        var body: [String: Any] = ["action": action]
        switch action {
        case "chooseCubes", "openCube":
            guard let id = request["id"] as? String, CubeResults.valid(id) else {
                return finish(["error": L("任务 ID 无效。", "Invalid task ID.")])
            }
            if action == "chooseCubes" {
                let picker = NSOpenPanel()
                picker.canChooseFiles = false
                picker.canChooseDirectories = true
                picker.message = L("选择该任务的 MolRelay 结果文件夹。", "Choose this task’s MolRelay result folder.")
                guard picker.runModal() == .OK, let folder = picker.url else { return finish(cancel) }
                guard let results = CubeResults(folder, id: id) else {
                    return finish(["error": L("任务不匹配或没有完整的 Cube 文件。", "Wrong task or missing Cube files.")])
                }
                UserDefaults.standard.set(folder, forKey: "cubeFolder." + id)
                return finish(["id": id, "files": results.files])
            }
            guard let name = request["name"] as? String, let results = CubeResults.find(id),
                  let row = results.files.first(where: { $0["name"] as? String == name }),
                  let text = results.read(name) else {
                return finish(["error": L("文件缺失、已更改或超过 64 MB，请重新下载。", "File missing, changed or over 64 MB. Download again.")])
            }
            let warning = row["review"] as? Bool == true ? L(" · 需复核", " · Review required") : ""
            let title = "Electron Cloud · " + name + " · " + String(id.prefix(8)) + warning
            cloud?.close()
            cloud = ElectronCloud(resources: resources, title: title, name: name, text: text) { [weak self] error in
                if let error {
                    self?.finish(["error": (self?.L("电子云加载失败：", "Electron Cloud failed: ") ?? "") + error])
                } else { self?.finish(["opened": name]) }
            }
            return
        case "invalidate":
            preview = nil
            if request["discard"] as? Bool == true { drawing = nil }
            operating = false
            return
        case "catalog":
            break
        case "selectDrawing":
            preview = nil
            drawing = nil
            let picker = NSOpenPanel()
            picker.allowedContentTypes = ["mol","cdxml"].compactMap { UTType(filenameExtension:$0) }
            guard picker.runModal() == .OK, let file = picker.url else { return finish(cancel) }
            return inspect(DrawingInput.readDrawing(file))
        case "pasteDrawing":
            return inspect(DrawingInput.pasteDrawing(.general))
        case "conformer":
            guard let drawing, let kind = drawing.draft["mode"] as? String,
                  let text = drawing.draft["text"] as? String else { return inspect(nil) }
            return inspect(["mode":kind,"text":text],
                           use3D: request["use3d"] as? Bool == true)
        case "import":
            let picker = NSOpenPanel()
            picker.allowedContentTypes = [UTType(filenameExtension: "xyz") ?? .plainText]
            guard picker.runModal() == .OK, let file = picker.url else { return finish(cancel) }
            guard file.pathExtension.lowercased() == "xyz",
                  let attrs = try? file.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey]),
                  attrs.isRegularFile == true, (attrs.fileSize ?? .max) <= 65536,
                  let text = try? String(contentsOf: file, encoding: .utf8) else {
                return finish(["error": L("请选择不超过 64 KB 的 UTF-8 XYZ 文件。", "Choose a UTF-8 XYZ file no larger than 64 KB.")])
            }
            return finish(["xyz": text])
        case "preview":
            preview = nil
            if request["mode"] as? String == "drawing" {
                guard let drawing, drawing.ref == request["ref"] as? String else {
                    return finish(["error":L("结构已更改，请重新导入。", "The structure changed; import it again.")])
                }
                var draft = drawing.draft
                draft["options"] = request["options"]
                draft["selection"] = request["selection"]
                body["draft"] = draft
            } else {
                guard let mode = request["mode"] as? String, ["text","cas","xyz","smiles"].contains(mode) else {
                    return finish(["error":L("请使用原生结构导入。", "Use the native structure import.")])
                }
                body["draft"] = request.filter { $0.key != "action" }
            }
        case "batchPreview":
            guard let draft = request["draft"] as? [String:Any] else {
                return finish(["error":L("批次预览参数无效。", "Invalid batch preview parameters.")])
            }
            body["draft"] = draft
        case "batchSubmit":
            guard let pending = batchPreview, let id = request["id"] as? String,
                  id == pending.id else {
                return finish(["error":L("批次预览已失效，请重新生成。", "The batch preview has expired; generate it again.")])
            }
            body["id"] = id
            body["batch"] = pending.json
            guard let secret = authorize(L("提交批次", "Submit batch"), id: id) else { return finish(cancel) }
            guard secret.utf8.count >= 24, secret.utf8.allSatisfy({ (32...126).contains($0) }),
                  secret.first != " ", secret.last != " " else {
                return finish(["error": L("请检查口令长度、字符和首尾空格。", "Check the passphrase length, characters and surrounding spaces.")])
            }
            body["passphrase"] = secret
        case "recover":
            guard let id = request["id"] as? String, id.count == 32,
                  id.allSatisfy({ $0.isASCII && $0.isHexDigit }) else {
                return finish(["error": L("任务 ID 无效。", "Invalid task ID.")])
            }
            body["id"] = id
            body["label"] = String((request["label"] as? String ?? "").prefix(120))
            guard let secret = authorize(L("恢复任务", "Recover task"),
                id: id + "\n" + L("旧任务将标记为失败，并用相同输入新建一个任务。", "The old task will be marked failed; a new task with the same input will be queued.")) else {
                return finish(cancel)
            }
            guard secret.utf8.count >= 24, secret.utf8.allSatisfy({ (32...126).contains($0) }),
                  secret.first != " ", secret.last != " " else {
                return finish(["error": L("请检查口令长度、字符和首尾空格。", "Check the passphrase length, characters and surrounding spaces.")])
            }
            body["passphrase"] = secret
        case "recoverAll":
            if let raw = request["labels"] as? [String: Any] {
                var labels: [String: String] = [:]
                for (key, value) in raw {
                    guard key.count == 32, key.allSatisfy({ $0.isASCII && $0.isHexDigit }),
                          let text = value as? String else { continue }
                    labels[key] = String(text.prefix(120))
                }
                body["labels"] = labels
            }
            guard let secret = authorize(L("一键恢复", "One-click recovery"),
                id: L("恢复断电中断的任务（旧任务失败、同名新任务重排），并在 win01 无心跳时启动登录任务。",
                      "Recover outage-interrupted tasks (old tasks failed, same-name replacements queued) and start the win01 logon task if its heartbeat is stale.")) else {
                return finish(cancel)
            }
            guard secret.utf8.count >= 24, secret.utf8.allSatisfy({ (32...126).contains($0) }),
                  secret.first != " ", secret.last != " " else {
                return finish(["error": L("请检查口令长度、字符和首尾空格。", "Check the passphrase length, characters and surrounding spaces.")])
            }
            body["passphrase"] = secret
        case "cancel":
            guard let id = request["id"] as? String, id.count == 32,
                  id.allSatisfy({ $0.isASCII && $0.isHexDigit }) else {
                return finish(["error": L("任务 ID 无效。", "Invalid task ID.")])
            }
            body["id"] = id
            guard let secret = authorize(L("取消任务", "Cancel task"),
                id: id + "\n" + L("将终止相关计算进程并删除本次任务的文件，不能恢复。", "This stops the related process and deletes this task's files; it cannot be undone.")) else {
                return finish(cancel)
            }
            guard secret.utf8.count >= 24, secret.utf8.allSatisfy({ (32...126).contains($0) }),
                  secret.first != " ", secret.last != " " else {
                return finish(["error": L("请检查口令长度、字符和首尾空格。", "Check the passphrase length, characters and surrounding spaces.")])
            }
            body["passphrase"] = secret
        case "batchCancel":
            guard let id = request["id"] as? String, id.count == 32,
                  id.allSatisfy({ $0.isASCII && $0.isHexDigit }) else {
                return finish(["error": L("批次 ID 无效。", "Invalid batch ID.")])
            }
            body["id"] = id
            guard let secret = authorize(L("一键停止批次", "Stop whole batch"),
                id: id + "\n" + L("将取消此批次所有等待、排队和运行中的步骤，并终止相关 Windows 计算进程、删除未完成尝试的文件。已回传的结果保留；不可恢复。",
                                "This cancels every waiting, queued and running step in this batch, stops the associated Windows calculations and deletes unfinished attempts. Returned results are kept; this cannot be undone.")) else {
                return finish(cancel)
            }
            guard secret.utf8.count >= 24, secret.utf8.allSatisfy({ (32...126).contains($0) }),
                  secret.first != " ", secret.last != " " else {
                return finish(["error": L("请检查口令长度、字符和首尾空格。", "Check the passphrase length, characters and surrounding spaces.")])
            }
            body["passphrase"] = secret
        case "batchExplain", "jobExplain":
            guard let id = request["id"] as? String, id.count == 32,
                  id.allSatisfy({ $0.isASCII && $0.isHexDigit }) else {
                return finish(["error": L("任务 ID 无效。", "Invalid task ID.")])
            }
            body["id"] = id
            let job = action == "jobExplain"
            guard let secret = authorize(job ? L("与 AI 讨论任务结果", "Discuss task result with AI") : L("大模型解读", "LLM batch reading"),
                id: id + "\n" + (job
                    ? L("读取任务摘要并发送给已配置的大模型接口；不会提交或改动队列。",
                        "Read the task digest and send it to the configured LLM endpoint; the queue is not changed.")
                    : L("读取批次摘要并发送给已配置的大模型接口；不会提交或改动队列。",
                        "Read the batch digest and send it to the configured LLM endpoint; the queue is not changed."))) else {
                return finish(cancel)
            }
            guard secret.utf8.count >= 24, secret.utf8.allSatisfy({ (32...126).contains($0) }),
                  secret.first != " ", secret.last != " " else {
                return finish(["error": L("请检查口令长度、字符和首尾空格。", "Check the passphrase length, characters and surrounding spaces.")])
            }
            body["passphrase"] = secret
        case "resultContext":
            guard let target = request["target"] as? [String: String],
                  let kind = target["kind"], ["job","batch"].contains(kind),
                  let id = target["id"], id.count == 32, id.allSatisfy({ $0.isHexDigit }),
                  let notes = request["research"] as? [String: String] else {
                return finish(["error": L("研究背景无效。", "Invalid research context.")])
            }
            body["target"] = ["kind": kind, "id": id]
            body["research"] = notes
        case "resultFollowup":
            guard let digest = request["digest"] as? [String: Any],
                  let history = request["history"] as? [[String: Any]] else {
                return finish(["error": L("结果讨论参数无效。", "Invalid result discussion parameters.")])
            }
            body["digest"] = digest
            body["history"] = history
        case "resultOpen":
            guard let target = request["target"] as? [String: Any],
                  let kind = target["kind"] as? String,
                  let id = target["id"] as? String else {
                return finish(["error": L("结果引用无效。", "Invalid result reference.")])
            }
            body["target"] = ["kind": kind, "id": id]
            body["force"] = (request["force"] as? Bool) ?? false
        case "resultRefresh":
            guard let id = request["id"] as? String, id.count == 32,
                  id.allSatisfy({ $0.isASCII && $0.isHexDigit }) else {
                return finish(["error": L("批次 ID 无效。", "Invalid batch ID.")])
            }
            body["id"] = id
            guard let secret = authorize(L("刷新结果证据", "Refresh result evidence"),
                id: id + "\n" + L("只读取最新批次状态与结果摘要，不调用大模型，也不改动队列。",
                                "Read the latest batch state and result digest only; no LLM call and no queue changes.")) else {
                return finish(cancel)
            }
            guard secret.utf8.count >= 24, secret.utf8.allSatisfy({ (32...126).contains($0) }),
                  secret.first != " ", secret.last != " " else {
                return finish(["error": L("请检查口令长度、字符和首尾空格。", "Check the passphrase length, characters and surrounding spaces.")])
            }
            body["passphrase"] = secret
        case "llmSettings":
            break
        case "llmConfig":
            guard let endpoint = request["endpoint"] as? String,
                  let model = request["model"] as? String else {
                return finish(["error": L("模型设置不完整。", "Incomplete model settings.")])
            }
            body["endpoint"] = endpoint
            body["model"] = model
            body["api_key"] = request["api_key"] as? String ?? ""
        case "agentStructure":
            guard let kind = request["kind"] as? String,
                  let text = request["text"] as? String else {
                return finish(["error": L("请选择单个 ChemDraw 结构或输入 SMILES。", "Choose one ChemDraw structure or enter a SMILES.")])
            }
            body["kind"] = kind
            body["text"] = text
            body["use_3d"] = false
        case "agentPlan":
            guard let messages = request["messages"] as? [[String: Any]],
                  let structure = request["structure"] as? [String: Any],
                  let kind = structure["kind"] as? String,
                  let text = structure["text"] as? String else {
                return finish(["error": L("规划参数无效。", "Invalid planning parameters.")])
            }
            body["messages"] = messages
            body["structure"] = ["kind": kind, "text": text]
            self.batchPreview = nil
        case "appendCubes":
            guard let id = request["id"] as? String, id.count == 32,
                  id.allSatisfy({ $0.isASCII && $0.isHexDigit }) else {
                return finish(["error": L("任务 ID 无效。", "Invalid task ID.")])
            }
            guard let mode = request["mode"] as? String,
                  ["density", "frontier", "density+frontier"].contains(mode) else {
                return finish(["error": L("电子结构文件选项无效。", "Invalid electronic-structure option.")])
            }
            var folder: URL?
            if let download = lastDownload, download.id == id,
               FileManager.default.fileExists(atPath: download.folder.appendingPathComponent("job.fchk").path) {
                folder = download.folder
            } else if let downloads = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first {
                let named = downloads.appendingPathComponent("MolRelay-" + id)
                if FileManager.default.fileExists(atPath: named.appendingPathComponent("job.fchk").path) {
                    folder = named
                }
            }
            if folder == nil {
                let picker = NSOpenPanel()
                picker.canChooseDirectories = true
                picker.canChooseFiles = false
                picker.canCreateDirectories = false
                picker.prompt = L("使用这个文件夹", "Use this folder")
                picker.message = L("选择该任务已下载的结果文件夹（里面应有 job.fchk）", "Choose the task's downloaded result folder (it must contain job.fchk).")
                picker.directoryURL = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
                guard picker.runModal() == .OK, let picked = picker.url else { return finish(cancel) }
                guard FileManager.default.fileExists(atPath: picked.appendingPathComponent("job.fchk").path) else {
                    return finish(["error": L("这个文件夹里没有 job.fchk，请选择该任务已下载的结果文件夹。", "This folder has no job.fchk; choose the task's downloaded result folder.")])
                }
                folder = picked
            }
            guard let folder else {
                return finish(["error": L("请选择该任务已下载的结果文件夹。", "Choose the downloaded result folder for this task.")])
            }
            body["id"] = id
            body["mode"] = mode
            body["folder"] = folder.path
            guard let secret = authorize(L("追加生成电子结构文件", "Append electronic-structure files"),
                id: id + "\n" + L("用已下载的 job.fchk 直接 cubegen；不会重跑 SCF。", "Run cubegen directly on the downloaded job.fchk; SCF is not rerun.")) else {
                return finish(cancel)
            }
            guard secret.utf8.count >= 24, secret.utf8.allSatisfy({ (32...126).contains($0) }),
                  secret.first != " ", secret.last != " " else {
                return finish(["error": L("请检查口令长度、字符和首尾空格。", "Check the passphrase length, characters and surrounding spaces.")])
            }
            body["passphrase"] = secret
        case "note":
            guard let download = lastDownload, let id = request["id"] as? String, download.id == id,
                  let note = request["note"] as? String, !note.isEmpty, note.utf8.count <= 4096 else {
                return finish(["error":L("请先下载结果，再填写复核意见。", "Download the result before adding a review note.")])
            }
            let entry = ["id":id, "time":ISO8601DateFormatter().string(from: Date()), "note":note]
            let url = download.folder.appendingPathComponent("review-" + UUID().uuidString + ".json")
            do {
                let data = try JSONSerialization.data(withJSONObject:entry)
                try data.write(to:url, options:.withoutOverwriting)
                return finish(["recorded":true])
            } catch {
                return finish(["error":L("无法写入原结果目录，请检查权限。", "Cannot write to the original result folder; check permissions.")])
            }
        case "submit", "download":
            guard let id = request["id"] as? String, id.count == 32,
                  id.allSatisfy({ $0.isASCII && $0.isHexDigit }) else {
                return finish(["error": L("任务 ID 无效。", "Invalid task ID.")])
            }
            if action == "submit" {
                guard let preview, id == preview.id else {
                    return finish(["error": L("预览已失效，请重新生成。", "The preview has expired; generate it again.")])
                }
                body["submission"] = preview.submission
                body["receipt"] = preview.receipt
            } else {
                let picker = NSOpenPanel()
                picker.canChooseDirectories = true
                picker.canChooseFiles = false
                picker.canCreateDirectories = true
                picker.prompt = L("保存到这里", "Save here")
                picker.message = L("将在选定位置新建独立的结果文件夹。", "A new result folder will be created at the chosen location.")
                picker.directoryURL = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
                guard picker.runModal() == .OK, let folder = picker.url else { return finish(cancel) }
                body["folder"] = folder.path
                body["id"] = id
                body["attempt"] = attempts[id]
            }
            guard let secret = authorize(action == "submit" ? L("提交计算", "Submit calculation") : L("下载结果", "Download result"), id: action == "submit" ? id + "\n" + (preview?.summary ?? "") : id) else {
                return finish(cancel)
            }
            guard secret.utf8.count >= 24, secret.utf8.allSatisfy({ (32...126).contains($0) }),
                  secret.first != " ", secret.last != " " else {
                return finish(["error": L("请检查口令长度、字符和首尾空格。", "Check the passphrase length, characters and surrounding spaces.")])
            }
            body["passphrase"] = secret
        default:
            return finish(["error": L("不支持该操作。", "This operation is not supported.")])
        }
        if action == "download" || action == "batchExplain" || action == "jobExplain" || action == "resultFollowup" || action == "resultOpen" || action == "resultRefresh" || action == "agentPlan" { body["progress"] = true }
        guard let data = try? JSONSerialization.data(withJSONObject: body) else {
            return finish(["error": L("输入格式错误，请检查参数。", "Invalid input format; check the parameters.")])
        }
        let explaining = action == "batchExplain" || action == "jobExplain" || action == "resultFollowup" || action == "resultOpen" || action == "resultRefresh" || action == "agentPlan"
        if explaining { explainEpoch += 1 }
        let epoch = explainEpoch
        let onProgress: (([String: Any]) -> Void)?
        if action == "download" {
            onProgress = { [weak self] payload in self?.reply("downloadProgress", payload) }
        } else if explaining {
            onProgress = { [weak self] payload in
                guard let self, self.explainEpoch == epoch else { return }
                self.reply(action == "agentPlan" ? "agentProgress" : "insightProgress", payload)
            }
        } else {
            onProgress = nil
        }
        let onStarted: ((Process) -> Void)? = explaining ? { [weak self] task in
            guard let self else { return }
            if self.explainEpoch == epoch && self.operating {
                self.explainProcess = task
            } else {
                task.terminate()
            }
        } : nil
        run("bridge.py", input: data, limited: action == "preview",
            progress: onProgress, started: onStarted) { result in
            if explaining {
                guard self.explainEpoch == epoch else { return }
                self.explainProcess = nil
            }
            guard var result else {
                return self.finish(["error": self.L("操作未确认，请核对队列或本机环境。", "Operation not confirmed; check the queue or local environment.")])
            }
            if action == "preview", let id = result["id"] as? String,
               let json = result.removeValue(forKey: "submission") as? String,
               let receipt = result.removeValue(forKey: "receipt") as? String,
               let deck = result["deck"] as? String {
                self.preview = (id, json, receipt, deck.components(separatedBy:"\n").prefix(8).joined(separator:"\n"))
            }
            if action == "batchPreview", let id = result["id"] as? String,
               let json = result["batch"] as? String {
                self.batchPreview = (id, json)
            }
            if action == "agentPlan", let preview = result["preview"] as? [String: Any],
               let id = preview["id"] as? String, let json = preview["batch"] as? String {
                self.batchPreview = (id, json)
            }
            if action == "batchSubmit" {
                if let error = result["error"] as? String {
                    if let id = request["id"] as? String { result["error"] = error + " ID " + id }
                } else {
                    self.batchPreview = nil
                }
            }
            if action == "submit", let id = self.preview?.id {
                if let error = result["error"] as? String {
                    result["error"] = error + " ID " + id
                } else {
                    self.preview = nil
                }
            }
            if action == "download", let path = result.removeValue(forKey: "saved") as? String {
                let folder = URL(fileURLWithPath:path)
                if let id = request["id"] as? String {
                    self.lastDownload = (id,folder)
                    if CubeResults(folder, id: id) != nil {
                        UserDefaults.standard.set(folder, forKey: "cubeFolder." + id)
                    }
                }
                NSWorkspace.shared.activateFileViewerSelecting([folder])
            }
            if action == "appendCubes", let id = request["id"] as? String,
               let path = result["saved"] as? String {
                let folder = URL(fileURLWithPath: path)
                self.lastDownload = (id, folder)
                UserDefaults.standard.set(folder, forKey: "cubeFolder." + id)
                NSWorkspace.shared.activateFileViewerSelecting([folder])
            }
            self.finish(result)
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

let app = NSApplication.shared
let panel = Panel()
app.delegate = panel
app.setActivationPolicy(.regular)
app.run()
