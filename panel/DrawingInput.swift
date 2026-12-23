import AppKit

// Native-only sources. The page cannot supply a path or a pasteboard type.
enum DrawingInput {
  static func readDrawing(_ url: URL) -> [String: String]? {
    let kind = url.pathExtension.lowercased()
    guard url.isFileURL, ["mol", "cdxml"].contains(kind),
      let attrs = try? url.resourceValues(forKeys: [
        .fileSizeKey, .isRegularFileKey, .isSymbolicLinkKey,
      ]),
      attrs.isRegularFile == true, attrs.isSymbolicLink == false,
      (attrs.fileSize ?? .max) <= 262144,
      let file = try? FileHandle(forReadingFrom: url)
    else { return nil }
    defer { try? file.close() }
    guard let bytes = try? file.read(upToCount: 262145), bytes.count <= 262144,
      let text = String(data: bytes, encoding: .utf8)
    else { return nil }
    return ["mode": kind, "text": text]
  }

  static func droppedDrawing(_ board: NSPasteboard) -> [String: String]? {
    guard let items = board.pasteboardItems, items.count == 1,
      let path = items.first?.string(forType: .fileURL), let url = URL(string: path),
      url.isFileURL, (url.host ?? "").isEmpty || url.host == "localhost"
    else { return nil }
    return readDrawing(url)
  }

  static func pasteDrawing(_ board: NSPasteboard) -> [String: String]? {
    guard let items = board.pasteboardItems, items.count == 1, let item = items.first else {
      return nil
    }
    // Only known text representations, never PDF, private binary CDX or HTML.
    if let bytes = item.data(forType: .string) {
      guard bytes.count <= 262144, let text = String(data: bytes, encoding: .utf8) else {
        return nil
      }
      let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
      if trimmed.hasPrefix("<") { return ["mode": "cdxml", "text": text] }
      if text.contains("V2000") || text.contains("V3000") { return ["mode": "mol", "text": text] }
      if trimmed.utf8.count <= 250 && !trimmed.contains("\n") {
        return ["mode": "smiles", "text": trimmed]
      }
    }
    return nil
  }

}
