// Person outlines, faces and head tracking with Apple's Vision framework. Everything runs on this Mac.
//   outline <outdir> <image>...        one greyscale mask per image, same size as the image
//   faces <image>...                   name x y w h of the biggest face (0-1, from the top left), or "name -"
//   track <x> <y> <w> <h> <image>...   follow that box through the images in order: name x y w h confidence
import AppKit
import CoreImage
import Vision

let args = CommandLine.arguments
func name(_ p: String) -> String { (p as NSString).lastPathComponent }
func image(_ p: String) -> CGImage {
  guard let s = CGImageSourceCreateWithURL(URL(fileURLWithPath: p) as CFURL, nil), let i = CGImageSourceCreateImageAtIndex(s, 0, nil) else {
    FileHandle.standardError.write("can't read \(p)\n".data(using: .utf8)!); exit(2)
  }
  return i
}
func line(_ n: String, _ b: CGRect, _ c: Float) { print(n, String(format: "%.5f %.5f %.5f %.5f %.3f", b.minX, 1 - b.maxY, b.width, b.height, c)) }

switch args.count > 2 ? args[1] : "" {
case "outline":
  let ctx = CIContext(), handler = VNSequenceRequestHandler(), req = VNGeneratePersonSegmentationRequest()
  req.qualityLevel = .accurate
  req.outputPixelFormat = kCVPixelFormatType_OneComponent8
  for p in args[3...] {
    let i = CIImage(cgImage: image(p))
    try handler.perform([req], on: i)
    guard let b = req.results?.first?.pixelBuffer else { print(name(p), "-"); continue }
    let m = CIImage(cvPixelBuffer: b)
    let s = m.transformed(by: CGAffineTransform(scaleX: i.extent.width / m.extent.width, y: i.extent.height / m.extent.height))
    try ctx.writePNGRepresentation(of: s, to: URL(fileURLWithPath: args[2]).appendingPathComponent(name(p)), format: .L8, colorSpace: CGColorSpace(name: CGColorSpace.linearGray)!)
    print(name(p), "ok")
  }
case "faces":
  for p in args[2...] {
    let r = VNDetectFaceRectanglesRequest()
    try VNImageRequestHandler(cgImage: image(p)).perform([r])
    if let f = r.results?.max(by: { $0.boundingBox.width * $0.boundingBox.height < $1.boundingBox.width * $1.boundingBox.height }) { line(name(p), f.boundingBox, f.confidence) } else { print(name(p), "-") }
  }
case "track":
  let v = args[2...5].map { Double($0)! }
  var o = VNDetectedObjectObservation(boundingBox: CGRect(x: v[0], y: 1 - v[1] - v[3], width: v[2], height: v[3]))
  let handler = VNSequenceRequestHandler()
  for p in args[6...] {
    let r = VNTrackObjectRequest(detectedObjectObservation: o)
    r.trackingLevel = .accurate
    try handler.perform([r], on: image(p))
    if let n = r.results?.first as? VNDetectedObjectObservation { o = n }
    line(name(p), o.boundingBox, o.confidence)
  }
default:
  print("usage: vision outline|faces|track ...")
  exit(1)
}
