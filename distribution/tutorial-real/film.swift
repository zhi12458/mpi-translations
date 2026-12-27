import AppKit
import Foundation
import ScreenCaptureKit
import AVFoundation
@available(macOS 15.0, *)
class Film:NSObject, SCRecordingOutputDelegate {
    let sem = DispatchSemaphore(value:0)
    func recordingOutputDidFinishRecording(_ recordingOutput: SCRecordingOutput){print("saved");sem.signal()}
    func recordingOutput(_ recordingOutput: SCRecordingOutput, didFailWithError error: any Error){print(error);sem.signal()}
    func recordingOutputDidStartRecording(_ recordingOutput: SCRecordingOutput){print("recording");fflush(stdout)}
    func record() async throws {
        let a=CommandLine.arguments
        guard a.count > 1 else { throw CocoaError(.fileReadInvalidFileName) }
        let sc=try await SCShareableContent.excludingDesktopWindows(true,onScreenWindowsOnly:false)
        let wins=sc.windows.filter{$0.frame.width > 245 && $0.frame.height > 115 && (($0.title ?? "").contains(a[1]) || ($0.owningApplication?.applicationName ?? "").contains(a[1]))}
        for w in wins { print(w.windowID, w.owningApplication?.applicationName ?? "", w.frame.size) }
        if a.count<5 {return}
        guard let w=wins.first(where:{String($0.windowID)==a[2]}),
              let seconds = Double(a[3]), seconds.isFinite, seconds > 0
        else { throw CocoaError(.fileReadInvalidFileName) }
        let f=SCContentFilter(desktopIndependentWindow:w)
        let c=SCStreamConfiguration()
        c.width=Int(w.frame.width)*2;c.height=Int(w.frame.height)*2
        c.captureResolution = .best
        c.minimumFrameInterval = CMTime(value:1,timescale:25)
        c.showsCursor=true;c.showMouseClicks=true;c.capturesAudio=false
        let s=SCStream(filter:f,configuration:c,delegate:nil)
        let rc=SCRecordingOutputConfiguration()
        rc.outputURL=URL(fileURLWithPath:a[4])
        rc.outputFileType = .mp4
        let rec=SCRecordingOutput(configuration:rc,delegate:self)
        try s.addRecordingOutput(rec)
        try await s.startCapture()
        try await Task.sleep(for: .seconds(seconds))
        try await s.stopCapture()
        let result = await withCheckedContinuation { continuation in
            DispatchQueue.global().async { [sem] in
                continuation.resume(returning: sem.wait(timeout: .now() + 6) == .success)
            }
        }
        if !result { throw CocoaError(.fileWriteUnknown) }
    }
}
if #available(macOS 15.0,*) { _ = NSApplication.shared; try await Film().record()}
