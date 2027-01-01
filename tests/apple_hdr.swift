// Optional macOS calibration fixture. Synthetic pixels only. No camera, network, or audio.
import AVFoundation
import CoreVideo
import Foundation
import VideoToolbox

let target = URL(fileURLWithPath: CommandLine.arguments[1])
let writer = try AVAssetWriter(outputURL: target, fileType: .mov)
let w = 720
let h = 1280
let attrs: [String: Any] = [
  AVVideoCodecKey: AVVideoCodecType.hevc,
  AVVideoWidthKey: w, AVVideoHeightKey: h,
  AVVideoColorPropertiesKey: [
    AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_2020,
    AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_2100_HLG,
    AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_2020,
  ],
  AVVideoCompressionPropertiesKey: [
    AVVideoProfileLevelKey: kVTProfileLevel_HEVC_Main10_AutoLevel,
    AVVideoAverageBitRateKey: 5_500_000, AVVideoExpectedSourceFrameRateKey: 30,
    kVTCompressionPropertyKey_HDRMetadataInsertionMode as String: kVTHDRMetadataInsertionMode_Auto,
    kVTCompressionPropertyKey_PreserveDynamicHDRMetadata as String: false,
  ],
]
let input = AVAssetWriterInput(mediaType: .video, outputSettings: attrs)
let type = kCVPixelFormatType_420YpCbCr10BiPlanarVideoRange
let adapter = AVAssetWriterInputPixelBufferAdaptor(
  assetWriterInput: input,
  sourcePixelBufferAttributes: [
    kCVPixelBufferPixelFormatTypeKey as String: type, kCVPixelBufferWidthKey as String: w,
    kCVPixelBufferHeightKey as String: h,
  ])
writer.add(input)
guard writer.startWriting() else { fatalError("writer failed") }
writer.startSession(atSourceTime: .zero)
for i in 0..<150 {
  while !input.isReadyForMoreMediaData {
    if writer.status == .failed { fatalError("writer not ready") }
    Thread.sleep(forTimeInterval: 0.01)
  }
  var frame: CVPixelBuffer?
  CVPixelBufferPoolCreatePixelBuffer(nil, adapter.pixelBufferPool!, &frame)
  guard let f = frame else { fatalError("buffer") }
  CVBufferSetAttachment(
    f, kCVImageBufferColorPrimariesKey, kCVImageBufferColorPrimaries_ITU_R_2020, .shouldPropagate)
  CVBufferSetAttachment(
    f, kCVImageBufferTransferFunctionKey, kCVImageBufferTransferFunction_ITU_R_2100_HLG,
    .shouldPropagate)
  CVBufferSetAttachment(
    f, kCVImageBufferYCbCrMatrixKey, kCVImageBufferYCbCrMatrix_ITU_R_2020, .shouldPropagate)
  CVPixelBufferLockBaseAddress(f, [])
  for plane in 0...1 {
    let base = CVPixelBufferGetBaseAddressOfPlane(f, plane)!.assumingMemoryBound(to: UInt16.self)
    let stride = CVPixelBufferGetBytesPerRowOfPlane(f, plane) / 2
    for y in 0..<CVPixelBufferGetHeightOfPlane(f, plane) {
      for x in 0..<w {
        let row = y * (plane + 1)
        let lit = (x > i * 3 && x < i * 3 + 170 && row > 800 && row < 1000)
        let warm = (row > 400 && row < 750 && x > 95 && x < 630)
        let a = warm ? 565 : (lit ? 880 : (136 + 730 * x / w))
        let b = warm ? ((x % 2 == 0) ? 446 : 575) : 512
        base[y * stride + x] = UInt16(plane == 0 ? a : b) << 6
      }
    }
  }
  CVPixelBufferUnlockBaseAddress(f, [])
  guard adapter.append(f, withPresentationTime: CMTime(value: Int64(i), timescale: 30)) else {
    fatalError("append failed")
  }
}
input.markAsFinished()
let done = DispatchSemaphore(value: 0)
writer.finishWriting { done.signal() }
done.wait()
guard writer.status == .completed else { fatalError("finish failed") }
print("PASS encoded 150 Apple HEVC frames")
