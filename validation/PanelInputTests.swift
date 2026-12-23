import AppKit

// Uses a private pasteboard. Never inspect or replace the user's clipboard.
@main
struct PanelInputTests {
  static func main() throws {
    let board = NSPasteboard.withUniqueName()
    defer { board.releaseGlobally() }
    for name in [
      "lactic-S.mol", "lactic-R.mol", "ethanol.cdxml", "acetate.cdxml",
      "lactic-S.cdxml", "lactic-R.cdxml", "butene-E.cdxml", "butene-Z.cdxml",
    ] {
      let url = URL(fileURLWithPath: "examples/chemdraw/" + name).absoluteURL
      let text = try String(contentsOf: url, encoding: .utf8)
      let source = ["mode": url.pathExtension, "text": text]
      precondition(DrawingInput.readDrawing(url) == source)
      board.clearContents()
      board.setString(text, forType: .string)
      precondition(DrawingInput.pasteDrawing(board) == source)
      board.clearContents()
      board.setString(url.absoluteString, forType: .fileURL)
      precondition(DrawingInput.droppedDrawing(board) == source)
    }
    board.clearContents()
    board.setString("C[C@H](O)C(=O)O", forType: .string)
    precondition(DrawingInput.pasteDrawing(board)?["mode"] == "smiles")
    board.clearContents()
    board.setData(Data([1, 2, 3]), forType: .pdf)
    precondition(DrawingInput.pasteDrawing(board) == nil)
    board.clearContents()
    board.setString(String(repeating: "a", count: 262145), forType: .string)
    precondition(DrawingInput.pasteDrawing(board) == nil)
    print("Native file, drop URL, text paste and rejection checks passed")
  }
}
