import Cocoa
import WebKit
let app=NSApplication.shared
app.setActivationPolicy(.regular)
let w=NSWindow(contentRect:NSRect(x:0,y:0,width:1040,height:650),styleMask:[.titled,.closable,.resizable],backing:.buffered,defer:false)
w.title="MPI 教學閱讀器"
w.center()
let doc=URL(fileURLWithPath:CommandLine.arguments[1])
let view=WKWebView(frame:.zero)
w.contentView=view
var url=URLComponents(url:doc,resolvingAgainstBaseURL:false)!
if CommandLine.arguments.count>3 { url.fragment = CommandLine.arguments[3] }
view.loadFileURL(url.url!, allowingReadAccessTo:doc.deletingLastPathComponent())
w.makeKeyAndOrderFront(nil)
let folder=URL(fileURLWithPath:CommandLine.arguments[2])
let start=Date()
var busy=false
var prev=Data()
let activity=ProcessInfo.processInfo.beginActivity(options:[.userInitiated,.latencyCritical],reason:"Record tutorial")
let timer=Timer.scheduledTimer(withTimeInterval:0.075,repeats:true){timer in
    let t=Date().timeIntervalSince(start)
    if t>(CommandLine.arguments.count>3 ? 2 : 155) {NSApplication.shared.terminate(nil)}
    if busy {return}
    busy=true
    view.takeSnapshot(with:nil){img,err in
       defer{busy=false}
       guard let bit=img?.cgImage(forProposedRect:nil,context:nil,hints:nil) else{return}
       let image=NSBitmapImageRep(cgImage:bit)
       if let jpg=image.representation(using:.jpeg,properties:[.compressionFactor:0.93]), jpg != prev {
         try? jpg.write(to:folder.appendingPathComponent(String(format:"%09d.jpg",Int(t*1000))))
         prev=jpg
       }
    }
}
app.run()
