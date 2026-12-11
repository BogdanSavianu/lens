// Lens's video tool: decodes a recording's frames with their real timestamps (simctl's recordings have a variable frame
// rate: a frame is written only when the screen changes), and cuts short clips for fixtures. AVFoundation only.
//
//   lens-video info <file>
//       {"width", "height", "duration"}
//   lens-video frames <file> [--crop x,y,w,h] [--step n] [--from s] [--to s] [--gray]
//       stdout: one JSON line {"width", "height", "channels"}, then per frame an 8-byte little-endian double (seconds
//       from the file's start) and width × height × channels bytes (RGB, or Rec. 709 luma with --gray).
//       --crop is in the file's pixels; --step n averages n × n blocks.
//   lens-video cut <file> <out.mp4> [--crop x,y,w,h] [--step n] [--from s] [--to s]
//       the same frames, timestamps kept (shifted to start at 0), as H.264 at a high bitrate.
//   lens-video encode <out.mp4> <width> <height>
//       frames from stdin in `frames`' format (no header line) into a video: tests build recordings with it.
import AVFoundation
import CoreVideo
import Foundation

func fail(_ message: String) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(1)
}

struct Options {
    var crop: (Int, Int, Int, Int)? = nil
    var step = 1
    var from: Double = 0
    var to: Double? = nil
    var gray = false
}

func parse(_ args: ArraySlice<String>) -> Options {
    var o = Options()
    var it = args.makeIterator()
    while let a = it.next() {
        switch a {
        case "--crop":
            let v = (it.next() ?? "").split(separator: ",").compactMap { Int($0) }
            guard v.count == 4, v[2] > 0, v[3] > 0 else { fail("--crop takes x,y,w,h in pixels") }
            o.crop = (v[0], v[1], v[2], v[3])
        case "--step": o.step = max(1, Int(it.next() ?? "") ?? 1)
        case "--from": o.from = Double(it.next() ?? "") ?? 0
        case "--to": o.to = Double(it.next() ?? "")
        case "--gray": o.gray = true
        default: fail("unknown option \(a)")
        }
    }
    return o
}

func track(_ path: String) async -> (AVURLAsset, AVAssetTrack) {
    let asset = AVURLAsset(url: URL(fileURLWithPath: path))
    guard let t = try? await asset.loadTracks(withMediaType: .video).first else { fail("no video track in \(path)") }
    return (asset, t)
}

/// Every frame in the range, cropped and block-averaged, handed over as packed bytes.
func decode(_ path: String, _ o: Options, header: (Int, Int, Int) -> Void, frame: (Double, CVPixelBuffer?, [UInt8]) -> Void) async {
    let (asset, t) = await track(path)
    let size = (try? await t.load(.naturalSize)) ?? .zero
    let W = Int(size.width), H = Int(size.height)
    var (cx, cy, cw, ch) = o.crop ?? (0, 0, W, H)
    cx = max(0, min(cx, W - 1)); cy = max(0, min(cy, H - 1))
    cw = min(cw, W - cx); ch = min(ch, H - cy)
    let ow = cw / o.step, oh = ch / o.step, channels = o.gray ? 1 : 3
    guard ow > 0, oh > 0 else { fail("the crop is smaller than one step") }
    header(ow, oh, channels)

    guard let reader = try? AVAssetReader(asset: asset) else { fail("can't read \(path)") }
    let output = AVAssetReaderTrackOutput(track: t, outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA])
    output.alwaysCopiesSampleData = false
    reader.add(output)
    let duration = (try? await asset.load(.duration)) ?? .positiveInfinity
    let end = o.to.map { CMTime(seconds: $0, preferredTimescale: 600) } ?? duration
    let start = CMTime(seconds: o.from, preferredTimescale: 600)
    reader.timeRange = CMTimeRange(start: start, end: end)
    guard reader.startReading() else { fail("can't decode \(path): \(reader.error?.localizedDescription ?? "?")") }

    var out = [UInt8](repeating: 0, count: ow * oh * channels)
    let n = Double(o.step * o.step)
    while let sample = output.copyNextSampleBuffer() {
        guard let buf = CMSampleBufferGetImageBuffer(sample) else { continue }
        let pts = CMSampleBufferGetPresentationTimeStamp(sample).seconds
        if pts < o.from - 1e-6 { continue }
        CVPixelBufferLockBaseAddress(buf, .readOnly)
        let base = CVPixelBufferGetBaseAddress(buf)!.assumingMemoryBound(to: UInt8.self)
        let row = CVPixelBufferGetBytesPerRow(buf)
        for y in 0..<oh {
            for x in 0..<ow {
                var b = 0, g = 0, r = 0
                for dy in 0..<o.step {
                    let p = base + (cy + y * o.step + dy) * row + (cx + x * o.step) * 4
                    for dx in 0..<o.step {
                        b += Int(p[dx * 4]); g += Int(p[dx * 4 + 1]); r += Int(p[dx * 4 + 2])
                    }
                }
                let i = (y * ow + x) * channels
                if o.gray {
                    out[i] = UInt8(min(255, (0.2126 * Double(r) + 0.7152 * Double(g) + 0.0722 * Double(b)) / n + 0.5))
                } else {
                    out[i] = UInt8(Double(r) / n + 0.5); out[i + 1] = UInt8(Double(g) / n + 0.5); out[i + 2] = UInt8(Double(b) / n + 0.5)
                }
            }
        }
        CVPixelBufferUnlockBaseAddress(buf, .readOnly)
        frame(pts, buf, out)
    }
    if reader.status == .failed { fail("decoding stopped: \(reader.error?.localizedDescription ?? "?")") }
}

func info(_ path: String) async {
    let (asset, t) = await track(path)
    let size = (try? await t.load(.naturalSize)) ?? .zero
    let d = ((try? await asset.load(.duration)) ?? .zero).seconds
    print("{\"width\": \(Int(size.width)), \"height\": \(Int(size.height)), \"duration\": \(d)}")
}

func frames(_ path: String, _ o: Options) async {
    let stdout = FileHandle.standardOutput
    await decode(path, o, header: { w, h, c in
        stdout.write("{\"width\": \(w), \"height\": \(h), \"channels\": \(c)}\n".data(using: .utf8)!)
    }, frame: { pts, _, bytes in
        var t = pts
        var data = Data(bytes: &t, count: 8)
        data.append(contentsOf: bytes)
        stdout.write(data)
    })
}

/// H.264 out, each frame at its own time (variable frame rate kept).
final class Writer {
    let writer: AVAssetWriter
    var input: AVAssetWriterInput!
    var adaptor: AVAssetWriterInputPixelBufferAdaptor!
    var w = 0, h = 0, srcWidth = 0
    var first: Double? = nil

    init(_ dest: String) {
        let url = URL(fileURLWithPath: dest)
        try? FileManager.default.removeItem(at: url)
        guard let wr = try? AVAssetWriter(outputURL: url, fileType: .mp4) else { fail("can't write \(dest)") }
        writer = wr
    }

    func start(width: Int, height: Int) {
        srcWidth = width; w = width - width % 2; h = height - height % 2      // H.264 wants even sizes
        input = AVAssetWriterInput(mediaType: .video, outputSettings: [
            AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: w, AVVideoHeightKey: h,
            AVVideoCompressionPropertiesKey: [AVVideoAverageBitRateKey: w * h * 24, AVVideoMaxKeyFrameIntervalKey: 30]])
        input.expectsMediaDataInRealTime = false
        adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
            kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA, kCVPixelBufferWidthKey as String: w,
            kCVPixelBufferHeightKey as String: h])
        writer.add(input)
        writer.startWriting()
        writer.startSession(atSourceTime: .zero)
    }

    /// One RGB frame, `srcWidth` pixels a row.
    func append(_ pts: Double, _ bytes: [UInt8]) {
        if first == nil { first = pts }
        guard let pool = adaptor.pixelBufferPool else { fail("no pixel buffer pool") }
        var pb: CVPixelBuffer?
        CVPixelBufferPoolCreatePixelBuffer(nil, pool, &pb)
        guard let px = pb else { fail("no pixel buffer") }
        CVPixelBufferLockBaseAddress(px, [])
        let base = CVPixelBufferGetBaseAddress(px)!.assumingMemoryBound(to: UInt8.self)
        let row = CVPixelBufferGetBytesPerRow(px)
        for y in 0..<h {
            for x in 0..<w {
                let s = (y * srcWidth + x) * 3, d = y * row + x * 4
                base[d] = bytes[s + 2]; base[d + 1] = bytes[s + 1]; base[d + 2] = bytes[s]; base[d + 3] = 255
            }
        }
        CVPixelBufferUnlockBaseAddress(px, [])
        while !input.isReadyForMoreMediaData { usleep(1000) }
        adaptor.append(px, withPresentationTime: CMTime(seconds: pts - first!, preferredTimescale: 6000))
    }

    func finish(_ dest: String) async {
        guard input != nil else { fail("no frames to write") }
        input.markAsFinished()
        await writer.finishWriting()
        if writer.status != .completed { fail("writing \(dest) failed: \(writer.error?.localizedDescription ?? "?")") }
    }
}

func cut(_ path: String, _ dest: String, _ o: Options) async {
    var opts = o
    opts.gray = false
    let out = Writer(dest)
    await decode(path, opts, header: { ow, oh, _ in out.start(width: ow, height: oh) },
                 frame: { pts, _, bytes in out.append(pts, bytes) })
    await out.finish(dest)
}

/// Frames from stdin, as `frames` writes them (an 8-byte double, then width × height × 3 RGB bytes), into a video:
/// how tests build recordings of any situation.
func encode(_ dest: String, _ width: Int, _ height: Int) async {
    let out = Writer(dest)
    out.start(width: width, height: height)
    let size = 8 + width * height * 3
    let input = FileHandle.standardInput
    while true {
        let chunk = input.readData(ofLength: size)
        if chunk.count < size { break }
        let pts = chunk.prefix(8).withUnsafeBytes { $0.loadUnaligned(as: Double.self) }
        out.append(pts, [UInt8](chunk.dropFirst(8)))
    }
    await out.finish(dest)
}

let args = CommandLine.arguments
guard args.count >= 3 else { fail("usage: lens-video info|frames|cut|encode <file> …") }
switch args[1] {
case "info": await info(args[2])
case "frames": await frames(args[2], parse(args.dropFirst(3)))
case "cut":
    guard args.count >= 4 else { fail("usage: lens-video cut <file> <out.mp4> …") }
    await cut(args[2], args[3], parse(args.dropFirst(4)))
case "encode":
    guard args.count >= 5, let w = Int(args[3]), let h = Int(args[4]) else { fail("usage: lens-video encode <out.mp4> <width> <height>") }
    await encode(args[2], w, h)
default: fail("unknown command \(args[1])")
}
