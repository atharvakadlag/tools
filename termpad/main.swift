import Cocoa
import ApplicationServices

// ---- Config -------------------------------------------------------------
let itermID = "com.googlecode.iterm2"
let claudeDir = NSString(string: "~/Desktop/sarvamai").expandingTildeInPath
let kiviApp = "Kivi"
let swipeDist: Float = 0.12      // fraction of trackpad width
let tapMaxTime = 0.28            // seconds
let tapMaxMove: Float = 0.04
let doubleTapGap = 0.45
// ---------------------------------------------------------------------------

typealias MTCallback = @convention(c) (UnsafeMutableRawPointer?, UnsafeMutableRawPointer?, Int32, Double, Int32) -> Void
@_silgen_name("MTDeviceCreateList") func MTDeviceCreateList() -> Unmanaged<CFArray>
@_silgen_name("MTRegisterContactFrameCallback") func MTRegisterContactFrameCallback(_ d: UnsafeMutableRawPointer, _ cb: MTCallback)
@_silgen_name("MTDeviceStart") func MTDeviceStart(_ d: UnsafeMutableRawPointer, _ mode: Int32)

// ---- Actions ----------------------------------------------------------------
func itermFront() -> Bool { NSWorkspace.shared.frontmostApplication?.bundleIdentifier == itermID }

func osa(_ script: String) {   // in-process so the Automation permission is attributed to Termpad
    var err: NSDictionary?
    NSAppleScript(source: script)?.executeAndReturnError(&err)
    if let err = err { NSLog("termpad osa error: \(err)") }
}
func shiftTab(_ delta: Int) {
    osa("""
    tell application "iTerm"
      tell current window
        set n to count of tabs
        set cur to id of current session
        repeat with i from 1 to n
          if id of current session of tab i is cur then
            set j to ((i - 1 + (\(delta)) + n) mod n) + 1
            select tab j
            exit repeat
          end if
        end repeat
      end tell
    end tell
    """)
}
func prevTab()  { shiftTab(-1) }
func nextTab()  { shiftTab(1) }
func closeTab() { osa("tell application \"iTerm\" to tell current window to close current tab") }
func yesInClaude() { osa("tell application \"iTerm\" to tell current session of current window to write text \"\"") }
func newClaudeTab() {
    osa("""
    tell application "iTerm"
      tell current window
        create tab with default profile
        tell current session to write text "cd '\(claudeDir)' && claude"
      end tell
    end tell
    """)
}
func openKivi() { let p = Process(); p.launchPath = "/usr/bin/open"; p.arguments = ["-a", kiviApp]; try? p.run() }

// ---- Gesture recognizer -----------------------------------------------------------
enum Corner { case tl, tr, bl, br }
func corner(_ x: Float, _ y: Float) -> Corner? {   // y=1 is top
    let r = x > 0.68, l = x < 0.32, t = y > 0.68, b = y < 0.32
    if r && t { return .tr }; if l && b { return .bl }; if r && b { return .br }; if l && t { return .tl }
    return nil
}

var count = 0, maxFingers = 0
var startTime = 0.0
var firstPos = (x: Float(0), y: Float(0))       // centroid when session began
var threeStart: (x: Float, y: Float)? = nil     // centroid when 3rd finger landed
var lastPos = (x: Float(0), y: Float(0))
var fired = false
var lastTap: (c: Corner, t: Double)? = nil

func onEnd(_ now: Double) {
    defer { maxFingers = 0; fired = false; threeStart = nil }
    guard !fired, now - startTime < tapMaxTime else { return }
    let moved = hypot(lastPos.x - firstPos.x, lastPos.y - firstPos.y)
    guard moved < tapMaxMove else { return }
    if maxFingers == 3 { DispatchQueue.main.async { if itermFront() { newClaudeTab() } } }
    else if maxFingers == 1, let c = corner(firstPos.x, firstPos.y) {
        if let lt = lastTap, lt.c == c, now - lt.t < doubleTapGap {
            lastTap = nil
            DispatchQueue.main.async {
                guard itermFront() else { return }
                switch c { case .tr: closeTab(); case .bl: yesInClaude(); case .br: openKivi(); default: break }
            }
        } else { lastTap = (c, now) }
    }
}

let callback: MTCallback = { _, data, n, ts, _ in
    let n = Int(n)
    var live: [(Float, Float)] = []
    if let d = data, n > 0 {
        for i in 0..<n {
            let t = d + i * 96
            let state = t.load(fromByteOffset: 20, as: Int32.self)
            if state == 4 {   // touching
                live.append((t.load(fromByteOffset: 32, as: Float.self), t.load(fromByteOffset: 36, as: Float.self)))
            }
        }
    }
    let c = live.count
    let cx = live.isEmpty ? lastPos.x : live.map { $0.0 }.reduce(0, +) / Float(c)
    let cy = live.isEmpty ? lastPos.y : live.map { $0.1 }.reduce(0, +) / Float(c)
    if c == 0 {
        if count > 0 { onEnd(ts) }
    } else {
        if count == 0 { startTime = ts; firstPos = (cx, cy); maxFingers = c }
        if c > maxFingers { maxFingers = c }
        if c == 3 && threeStart == nil { threeStart = (cx, cy) }
        if c == 3, !fired, let s = threeStart {
            let dx = cx - s.x, dy = cy - s.y
            if abs(dx) > swipeDist && abs(dx) > 2 * abs(dy) {
                fired = true
                DispatchQueue.main.async { if itermFront() { dx > 0 ? nextTab() : prevTab() } }
            }
        }
        lastPos = (cx, cy)
    }
    count = c
}

// ---- Main -------------------------------------------------------------------------
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
osa("tell application \"iTerm\" to count windows")   // triggers the one-time Automation prompt

let list = MTDeviceCreateList().takeRetainedValue() as [AnyObject]
for dev in list {
    let p = Unmanaged.passUnretained(dev).toOpaque()
    MTRegisterContactFrameCallback(p, callback)
    MTDeviceStart(p, 0)
}
NSLog("termpad: listening on \(list.count) trackpad device(s)")
app.run()
