// aerialmux: remux a temporally-layered HEVC .mov (e.g. from x265 temporal-layers=5)
// so AVAssetWriter writes the 'tscl' / 'tsas' / 'sdtp' tables macOS Aerials need.
// Reads compressed samples (passthrough), reads each frame's NAL type and temporal
// id, attaches the matching CoreMedia sample attachments, writes a new .mov.
//
// usage: aerialmux <in.mov> <out.mov> [order.txt]
import AVFoundation
import CoreMedia

let args = CommandLine.arguments
guard args.count == 3 || args.count == 4 else {
    FileHandle.standardError.write("usage: aerialmux <in.mov> <out.mov> [order.txt]\n".data(using: .utf8)!)
    exit(2)
}
let orderPath: String? = args.count == 4 ? args[3] : nil
func fail(_ msg: String) -> Never {
    FileHandle.standardError.write("aerialmux: \(msg)\n".data(using: .utf8)!)
    exit(1)
}
let inURL = URL(fileURLWithPath: args[1])
let outURL = URL(fileURLWithPath: args[2])

let asset = AVURLAsset(url: inURL)
let sem = DispatchSemaphore(value: 0)
var videoTrack: AVAssetTrack?
Task { videoTrack = try? await asset.loadTracks(withMediaType: .video).first; sem.signal() }
sem.wait()
guard let track = videoTrack else { fail("no video track") }

let reader = try! AVAssetReader(asset: asset)
let out = AVAssetReaderTrackOutput(track: track, outputSettings: nil)
out.alwaysCopiesSampleData = true
reader.add(out)
guard reader.startReading() else { fail("reader: \(String(describing: reader.error))") }

struct FrameInfo { let nalType: Int; let tid: Int }
var samples: [CMSampleBuffer] = []
var infos: [FrameInfo] = []
var formatDesc: CMFormatDescription?

while let sb = out.copyNextSampleBuffer() {
    guard CMSampleBufferGetNumSamples(sb) == 1, let bb = CMSampleBufferGetDataBuffer(sb) else { continue }
    if formatDesc == nil { formatDesc = CMSampleBufferGetFormatDescription(sb) }
    let len = CMBlockBufferGetDataLength(bb)
    var bytes = [UInt8](repeating: 0, count: len)
    CMBlockBufferCopyDataBytes(bb, atOffset: 0, dataLength: len, destination: &bytes)
    var pos = 0
    var found: FrameInfo?
    while pos + 6 <= len {
        let n = Int(bytes[pos]) << 24 | Int(bytes[pos+1]) << 16 | Int(bytes[pos+2]) << 8 | Int(bytes[pos+3])
        let t = Int(bytes[pos+4] >> 1) & 0x3f
        let tid = Int(bytes[pos+5] & 7) - 1
        if t < 32 { found = FrameInfo(nalType: t, tid: tid); break }  // first VCL NAL
        pos += 4 + n
    }
    guard let info = found else { fail("sample \(samples.count) has no VCL NAL") }
    samples.append(sb)
    infos.append(info)
}
guard let fmt = formatDesc, !samples.isEmpty else { fail("no samples") }
let maxTid = infos.map(\.tid).max()!

// Profile/tier/level for the tscl entries come from the hvcC record.
var profileSpace = 0, tier = 0, profileIdc = 0, levelIdc = 0
var compat = Data(count: 4), constraint = Data(count: 6)
if let ext = CMFormatDescriptionGetExtension(fmt, extensionKey: kCMFormatDescriptionExtension_SampleDescriptionExtensionAtoms) as? [String: Any],
   let hvcC = ext["hvcC"] as? Data, hvcC.count >= 13 {
    let b = [UInt8](hvcC)
    profileSpace = Int(b[1] >> 6); tier = Int((b[1] >> 5) & 1); profileIdc = Int(b[1] & 0x1f)
    compat = Data(b[2..<6]); constraint = Data(b[6..<12]); levelIdc = Int(b[12])
}

var counts = [Int](repeating: 0, count: maxTid + 1)
var droppable = 0, tsa = 0
for (sb, info) in zip(samples, infos) {
    guard let arr = CMSampleBufferGetSampleAttachmentsArray(sb, createIfNecessary: true) else { continue }
    let dict = unsafeBitCast(CFArrayGetValueAtIndex(arr, 0), to: CFMutableDictionary.self)
    func set(_ k: CFString, _ v: Any) { CFDictionarySetValue(dict, Unmanaged.passUnretained(k).toOpaque(), Unmanaged.passUnretained(v as AnyObject).toOpaque()) }
    let level: [CFString: Any] = [
        kCMHEVCTemporalLevelInfoKey_TemporalLevel: info.tid,
        kCMHEVCTemporalLevelInfoKey_ProfileSpace: profileSpace,
        kCMHEVCTemporalLevelInfoKey_TierFlag: tier,
        kCMHEVCTemporalLevelInfoKey_ProfileIndex: profileIdc,
        kCMHEVCTemporalLevelInfoKey_ProfileCompatibilityFlags: compat,
        kCMHEVCTemporalLevelInfoKey_ConstraintIndicatorFlags: constraint,
        kCMHEVCTemporalLevelInfoKey_LevelIndex: levelIdc,
    ]
    set(kCMSampleAttachmentKey_HEVCTemporalLevelInfo, level as CFDictionary)
    // Match Apple's own files: a 'tsas' flag per frame, no 'stsa' group, and in 'sdtp'
    // only "not depended on" for the top layer (Apple leaves "depends on" unset).
    // The extra tables made the player's end-of-ramp still come up empty (grey desktop).
    // Clear flags carried over from the source container first (a re-mux reads them back).
    for key in [kCMSampleAttachmentKey_DependsOnOthers, kCMSampleAttachmentKey_IsDependedOnByOthers,
                kCMSampleAttachmentKey_HEVCStepwiseTemporalSubLayerAccess, kCMSampleAttachmentKey_HEVCTemporalSubLayerAccess,
                kCMSampleAttachmentKey_HEVCSyncSampleNALUnitType] {
        CFDictionaryRemoveValue(dict, Unmanaged.passUnretained(key).toOpaque())
    }
    let isTSA = info.nalType == 2 || info.nalType == 3
    let isDroppable = info.tid == maxTid
    set(kCMSampleAttachmentKey_HEVCTemporalSubLayerAccess, isTSA as CFBoolean)
    if isDroppable { set(kCMSampleAttachmentKey_IsDependedOnByOthers, kCFBooleanFalse!) }
    counts[info.tid] += 1
    if isDroppable { droppable += 1 }
    if isTSA { tsa += 1 }
}
print("samples \(samples.count), frames per temporal level \(counts), droppable \(droppable), TSA \(tsa)")

// Rebuild timing on a clean 240 fps grid (timescale 240000, 1000 per frame), laid out
// like Apple's files: DTS = decode index and PTS = display index, both from 0, so frames
// shown before they're decoded get negative composition offsets (QuickTime 'cslg').
// The wallpaper player reads raw media times ('originalPTS'): a timeline shifted by the
// reorder delay with an edit list to hide it leaves its end-of-ramp still empty.
let fps = 240.0
let tick: Int64 = 1000, scale: Int32 = 240000
// Display order comes from an order file (from display_order.py, one display index
// per frame in decode order) when given, else from the container timestamps.
let ptsFrames: [Int64]
if let orderPath = orderPath {
    let text = (try? String(contentsOfFile: orderPath, encoding: .utf8)) ?? ""
    ptsFrames = text.split(whereSeparator: \.isNewline).compactMap { Int64($0) }
    guard ptsFrames.count == samples.count else { fail("order file has \(ptsFrames.count) entries, stream has \(samples.count) frames") }
} else {
    ptsFrames = samples.map { Int64((CMSampleBufferGetPresentationTimeStamp($0).seconds * fps).rounded()) }
}
let delay = zip(ptsFrames.indices, ptsFrames).map { Int64($0.0) - $0.1 }.max()!
let sortedPts = ptsFrames.sorted()
guard sortedPts == Array(0..<Int64(samples.count)) else { fail("presentation times are not one per frame 0..n-1") }
samples = zip(samples.indices, samples).map { i, sb in
    var timing = CMSampleTimingInfo(duration: CMTime(value: tick, timescale: scale),
                                    presentationTimeStamp: CMTime(value: ptsFrames[i] * tick, timescale: scale),
                                    decodeTimeStamp: CMTime(value: Int64(i) * tick, timescale: scale))
    var copy: CMSampleBuffer?
    let st = CMSampleBufferCreateCopyWithNewTiming(allocator: nil, sampleBuffer: sb, sampleTimingEntryCount: 1,
                                                   sampleTimingArray: &timing, sampleBufferOut: &copy)
    guard st == noErr, let c = copy else { fail("retime \(st)") }
    return c
}
print("reorder delay \(delay) frames")
print("profile space \(profileSpace) tier \(tier) idc \(profileIdc) level \(levelIdc)")

try? FileManager.default.removeItem(at: outURL)
let writer = try! AVAssetWriter(outputURL: outURL, fileType: .mov)
let input = AVAssetWriterInput(mediaType: .video, outputSettings: nil, sourceFormatHint: fmt)
input.expectsMediaDataInRealTime = false
input.mediaTimeScale = 240000
writer.add(input)
writer.movieTimeScale = 600
guard writer.startWriting() else { fail("writer: \(String(describing: writer.error))") }
writer.startSession(atSourceTime: .zero)
for sb in samples {
    while !input.isReadyForMoreMediaData { usleep(1000) }
    if !input.append(sb) { fail("append: \(String(describing: writer.error))") }
}
input.markAsFinished()
writer.finishWriting { sem.signal() }
sem.wait()
if writer.status != .completed { fail("finish: \(String(describing: writer.error))") }
print("wrote \(outURL.path)")
