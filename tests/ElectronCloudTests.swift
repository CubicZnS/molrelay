// Synthetic local result folders. Run on macOS with the command in Tech-Spec.md.
import Foundation

@main
struct ElectronCloudTests {
    static func main() throws {
        let fm = FileManager.default
        let folder = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? fm.removeItem(at: folder) }
        let id = String(repeating: "a", count: 32)
        func write(_ name: String, _ contents: String) throws {
            try Data(contents.utf8).write(to: folder.appendingPathComponent(name))
        }
        try write("provenance.json", "{\"id\":\"\(id)\"}")
        try write("electronic.json", """
        {"files":{"density.cube":{"bytes":3,"ok":false},"alpha_homo.cube":{"bytes":3,"ok":true},
        "lumo.cube":{"bytes":3,"ok":true},"beta_lumo.cube":{"bytes":3,"ok":true},
        "job.log":{"bytes":3,"ok":true}}}
        """)
        try write("density.cube", "abc")
        try write("alpha_homo.cube", "def")
        try write("job.log", "ghi")
        try write("lumo.cube", "truncated")
        try fm.createSymbolicLink(at: folder.appendingPathComponent("beta_lumo.cube"),
                                  withDestinationURL: folder.appendingPathComponent("job.log"))
        precondition(CubeResults(folder, id: String(repeating: "b", count: 32)) == nil)
        precondition(CubeResults.find("../") == nil)
        let results = CubeResults(folder, id: id)!
        precondition(results.files.count == 2)
        precondition(results.files.first?["review"] as? Bool == true)
        precondition(results.read("alpha_homo.cube") == "def")
        for name in ["job.log", "../density.cube", "lumo.cube", "beta_lumo.cube", "homo.cube"] {
            precondition(results.read(name) == nil)
        }
        try write("electronic.json", "{")
        precondition(CubeResults(folder, id: id) == nil)
        print("Cube result checks passed")
    }
}
