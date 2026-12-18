// Decodes a selected holdings image locally, with normalized top-left coordinates.
import Foundation
import ImageIO
import Vision

do {
    let bytes = FileHandle.standardInput.readDataToEndOfFile()
    guard let source = CGImageSourceCreateWithData(bytes as CFData, nil),
          let info = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [String: Any],
          let width = info[kCGImagePropertyPixelWidth as String] as? Int,
          let height = info[kCGImagePropertyPixelHeight as String] as? Int,
          width > 0, height > 0, width <= 10000, height <= 10000, width * height <= 25_000_000,
          CGImageSourceGetCount(source) == 1 else { exit(2) }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    try VNImageRequestHandler(data: bytes).perform([request])
    let observations: [[String: Any]] = (request.results ?? []).compactMap { observation in
        guard let candidate = observation.topCandidates(1).first else { return nil }
        let rect = observation.boundingBox
        return ["text": candidate.string, "confidence": candidate.confidence,
                "box": [rect.minX, 1 - rect.maxY, rect.width, rect.height]]
    }
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: observations))
} catch {
    exit(3)
}
