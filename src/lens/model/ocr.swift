// lens-ocr <image.png>: the text Vision finds in an image, as JSON lines of {text, confidence, box: [x, y, w, h]}
// in pixels from the top-left. Compiled once by Lens (model/ocr.py) into its cache.
import Foundation
import Vision
import AppKit

guard CommandLine.arguments.count == 2,
      let image = NSImage(contentsOfFile: CommandLine.arguments[1]),
      let cg = image.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    FileHandle.standardError.write("usage: lens-ocr <image.png>\n".data(using: .utf8)!)
    exit(2)
}
let width = Double(cg.width), height = Double(cg.height)
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = false        // numbers and names must come back as drawn
request.minimumTextHeight = 0.006             // small labels on a tall phone screen
let handler = VNImageRequestHandler(cgImage: cg, options: [:])
do { try handler.perform([request]) } catch {
    FileHandle.standardError.write("vision failed: \(error)\n".data(using: .utf8)!)
    exit(1)
}
var out: [[String: Any]] = []
for observation in request.results ?? [] {
    guard let best = observation.topCandidates(1).first else { continue }
    let b = observation.boundingBox   // normalised, origin bottom-left
    out.append(["text": best.string, "confidence": Double(best.confidence),
                "box": [b.minX * width, (1 - b.maxY) * height, b.width * width, b.height * height]])
}
let data = try JSONSerialization.data(withJSONObject: out, options: [])
FileHandle.standardOutput.write(data)
