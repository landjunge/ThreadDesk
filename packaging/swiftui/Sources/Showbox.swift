import SwiftUI
import AVKit
import JavaScriptCore
import CryptoKit
import UniformTypeIdentifiers

// The existing films are vector programs. Only the application's bundled modules
// run in JavaScriptCore. There is no DOM, network bridge or external script loader.
final class ShowboxLibrary: ObservableObject {
    struct Topic: Decodable { let title: String; let pairs: [[String]] }
    struct Chapter: Decodable { let id: String; let topics: [Topic] }
    struct Film: Decodable { let produkt, titel, text, stil: String }
    let chapters: [Chapter]
    let films: [Film]
    let scene: JSContext
    static var resources: URL { (Bundle.main.resourceURL ?? Bundle.main.bundleURL).appendingPathComponent("Showbox") }
    static var isolated: Bool { ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"] != nil }

    static func source(_ name: String, in directory: URL = resources) -> String {
        let path = directory.appendingPathComponent(name + ".mjs")
        return (try? String(contentsOf: path, encoding: .utf8))?.replacingOccurrences(of: "export ", with: "") ?? ""
    }

    init(directory: URL = ShowboxLibrary.resources) {
        let js = JSContext()!
        scene = js
        let chapterSource = Self.source("family-story", in: directory).components(separatedBy: "async function download")[0]
        let collection = js.evaluateScript("""
        \(chapterSource)
        JSON.stringify(products.map(id => ({id,topics:[
            {title:'Family',pairs:chapters[id]},
            ...(guides[id]||[]).map(([title,...pairs])=>({title,pairs})),
            ...(labs[id]?[{title:'Zum Ausprobieren',pairs:[labs[id]]}]:[])
        ]})))
        """)?.toString() ?? ""
        chapters = (try? JSONDecoder().decode([Chapter].self, from: Data(collection.utf8))) ?? []
        let flow = Self.source("showbox-ablaeufe", in: directory)
        let grid = Self.source("showbox-drahtgitter", in: directory).components(separatedBy: "{ builder, place, project, world, wire, stars, ground, front, CAM, hsl, clamp, TAU, S, C, SHIPS")[0]
        let battles = Self.source("showbox-gefechte", in: directory).components(separatedBy: "from './showbox-drahtgitter.mjs';").last ?? ""
        let catalogue = js.evaluateScript("""
        const library = (function() {
          const flow = (function(){ \(flow)
              return [ABLAEUFE,ABLAUF_SCENES]; })();
          \(grid)
          const combat = (function(){ \(battles)
              return [GEFECHTE,GEFECHT_SCENES]; })();
          const films = [...flow[0], ...DRAHT, ...combat[0]].filter(f =>
            !['KiraBridge','4AllPass','TollGate','Agent Authority','KirOS'].includes(f.produkt));
          return { films, scenes: {...flow[1],...DRAHT_SCENES,...combat[1]} };
        })();
        JSON.stringify(library.films)
        """)?.toString() ?? ""
        films = (try? JSONDecoder().decode([Film].self, from: Data(catalogue.utf8))) ?? []
        js.evaluateScript(Self.graphics)
    }

    // Batch drawing commands into paths. One crossing per path rather than per vertex.
    private static let graphics = """
    function paint(stil, time) {
      let path=[], state={fillStyle:'#000', strokeStyle:'#000', lineWidth:1,
        globalAlpha:1, globalCompositeOperation:'source-over',font:'600 14px',
        textAlign:'left',textBaseline:'alphabetic',dash:[],lineDashOffset:0}, stack=[];
      const gradient = (kind,args) => ({kind,args,stops:[],addColorStop(t,c){this.stops.push([t,c])}});
      const batch=[];
      function flush() { if (batch.length) { fast(new Float64Array(batch)); batch.length=0; } }
      function call(op, p, attributes, text){flush();native(op,p,attributes,text)}
      function paintPath(kind,p){
        const color=kind===1?state.strokeStyle:state.fillStyle;
        if(typeof color!=='string'||state.dash.length){
          call(['rect','stroke','fill'][kind],p,state);return;
        }
        let rgba;
        if(color[0]==='#') {
          const hex=parseInt(color.length===4?color.slice(1).split('').map(x=>x+x).join(''):color.slice(1),16);
          rgba=[(hex>>16)/255,((hex>>8)&255)/255,(hex&255)/255,1];
        } else {
          const values=color.slice(color.indexOf('(')+1,-1).split(',').map(parseFloat);
          const [h,s,l,a=1]=values;
          if(color[0]==='h'){
            const scale=s/100*Math.min(l/100,1-l/100);
            const c=n=>{const k=(n+h/30)%12; return l/100-scale*Math.max(-1,Math.min(k-3,9-k,1))};
            rgba=[c(0),c(8),c(4),a];
          } else rgba=[h/255,s/255,l/255,a];
        }
        batch.push(kind,p.length,rgba[0],rgba[1],rgba[2],rgba[3]*state.globalAlpha,
            state.lineWidth,state.globalCompositeOperation==='lighter'?1:0);
        for(let i=0;i<p.length;i++)batch.push(p[i]);
      }
      const ctx={
        beginPath(){path=[]},moveTo(x,y){path.push(0,x,y)},lineTo(x,y){path.push(1,x,y)},
        arc(x,y,r,a,b){path.push(2,x,y,r,a,b)},closePath(){path.push(3)},
        ellipse(x,y,rx,ry,r,a,b){path.push(4,x,y,rx,ry,r,a,b)},
        stroke(){paintPath(1,path)},fill(){paintPath(2,path)},
        fillRect(...p){paintPath(0,p)},strokeRect(...p){call('border',p,state)},
        save(){stack.push({...state});call('save',[],null)},
        restore(){state=stack.pop();call('restore',[],null)},
        rotate(a){call('rotate',[a],null)},scale(x,y){call('scale',[x,y],null)},
        translate(x,y){call('translate',[x,y],null)},
        setLineDash(dash){state.dash=dash},
        fillText(text,x,y,w){call('text',[x,y,w||512],state,String(text))},
        measureText(text){return {width:text.length*parseFloat(state.font.split('px')[0].split(' ').pop())*.602}},
        createLinearGradient(...p){return gradient('linear',p)},
        createRadialGradient(...p){return gradient('radial',p)}
      };
      for (const key of [...Object.keys(state),'lineCap','lineJoin']) {
        Object.defineProperty(ctx,key,{get(){return state[key]},set(v){state[key]=v}});
      }
      const scene=library.scenes[stil];
      scene.draw(ctx,time<0 ? scene.still : time); flush();
    }
    """

    func frame(_ film: Film, time: Double, pixels: Int = 512) -> CGImage? {
        guard let context = CGContext(data:nil,width:pixels,height:pixels,bitsPerComponent:8,bytesPerRow:4*pixels,
                                      space:CGColorSpaceCreateDeviceRGB(),bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)
        else { return nil }
        let ratio = CGFloat(pixels) / 512
        context.translateBy(x:0,y:CGFloat(pixels))
        context.scaleBy(x:ratio,y:-ratio)
        draw(film,time:time,in:context)
        return context.makeImage()
    }

    func draw(_ film: Film, time: Double, in context: CGContext) {
        let canvas = ShowboxDrawing(context)
        let native: @convention(block) (String, [Double], JSValue, JSValue) -> Void = { op, args, settings, text in
            canvas.draw(op, args, settings, text)
        }
        let fast: @convention(block) (JSValue) -> Void = { values in
            let ctx = values.context.jsGlobalContextRef
            let array = JSValueToObject(ctx, values.jsValueRef, nil)
            let count = JSObjectGetTypedArrayLength(ctx, array, nil)
            guard count > 0, let bytes = JSObjectGetTypedArrayBytesPtr(ctx, array, nil) else { return }
            // Consume the array before re-entering the JavaScript VM.
            canvas.batch(UnsafeBufferPointer(start:bytes.assumingMemoryBound(to:Double.self), count:count))
        }
        scene.setObject(fast, forKeyedSubscript: "fast" as NSString)
        scene.setObject(native, forKeyedSubscript: "native" as NSString)
        scene.objectForKeyedSubscript("paint")?.call(withArguments: [film.stil, time])
        scene.setObject(nil, forKeyedSubscript: "fast" as NSString)
        scene.setObject(nil, forKeyedSubscript: "native" as NSString)
    }
}

private struct ShowboxDrawing {
    let cg: CGContext
    init(_ context: CGContext) { cg = context }

    private func color(_ css: String) -> NSColor {
        if css.hasPrefix("#") {
            let code = css.count == 4 ? css.dropFirst().map { "\($0)\($0)" }.joined() : String(css.dropFirst())
            let value = Int(code, radix: 16) ?? 0
            return NSColor(srgbRed: Double(value>>16&255)/255, green: Double(value>>8&255)/255,
                           blue: Double(value&255)/255, alpha: 1)
        }
        let v = css.split { "(),% ".contains($0) }.compactMap { Double($0) }
        guard v.count >= 3 else { return .white }
        let alpha = v.count > 3 ? v[3] : 1
        if css.hasPrefix("hsl") {
            let l = v[2]/100, b = l + v[1]/100 * min(l,1-l)
            return NSColor(hue: v[0]/360, saturation: b == 0 ? 0 : 2*(1-l/b), brightness: b, alpha: alpha)
        }
        return NSColor(srgbRed: v[0]/255, green: v[1]/255, blue: v[2]/255, alpha: alpha)
    }

    func draw(_ op: String, _ p: [Double], _ state: JSValue, _ text: JSValue) {
        switch op {
        case "save": cg.saveGState(); return
        case "restore": cg.restoreGState(); return
        case "translate": cg.translateBy(x: p[0], y: p[1]); return
        case "scale": cg.scaleBy(x: p[0], y: p[1]); return
        case "rotate": cg.rotate(by: p[0]); return
        default: break
        }
        let stroke = op == "border" || op == "stroke"
        let style = state.forProperty(stroke ? "strokeStyle" : "fillStyle")!
        cg.setAlpha(state.forProperty("globalAlpha").toDouble())
        cg.setBlendMode(state.forProperty("globalCompositeOperation").toString() == "lighter" ? .plusLighter : .normal)
        let ink = color(style.toString())
        if op == "text" {
            let font = state.forProperty("font").toString() ?? ""
            let size = font.components(separatedBy: "px")[0].split(separator: " ").last.flatMap { Double($0) } ?? 14
            let face = CTFontCreateWithName("Menlo-Bold" as CFString, size, nil)
            let label = NSAttributedString(string: text.toString() ?? "", attributes: [
                NSAttributedString.Key(kCTFontAttributeName as String): face,
                NSAttributedString.Key(kCTForegroundColorAttributeName as String): ink.cgColor
            ])
            let line = CTLineCreateWithAttributedString(label)
            let width = CTLineGetTypographicBounds(line, nil, nil, nil)
            let alignment = state.forProperty("textAlign").toString()
            let x = alignment == "center" ? -width/2 : (alignment == "right" ? -width : 0)
            let y = state.forProperty("textBaseline").toString() == "middle" ? size * 0.35 : 0
            cg.saveGState()
            cg.translateBy(x: p[0], y: p[1])
            cg.scaleBy(x: min(1,p[2]/max(width,1)), y: -1)
            cg.textMatrix = .identity
            cg.textPosition = CGPoint(x: x, y: -y)
            CTLineDraw(line, cg)
            cg.restoreGState()
            return
        }
        if stroke {
            cg.setStrokeColor(ink.cgColor)
            cg.setLineWidth(state.forProperty("lineWidth").toDouble())
            cg.setLineCap(.round)
            cg.setLineJoin(.round)
            cg.setLineDash(phase: state.forProperty("lineDashOffset").toDouble(),
                           lengths: (state.forProperty("dash").toArray() as? [Double] ?? []).map { CGFloat($0) })
        } else { cg.setFillColor(ink.cgColor) }
        if op == "rect" || op == "border" {
            let rect = CGRect(x:p[0], y:p[1], width:p[2], height:p[3])
            if stroke { cg.stroke(rect); return }
            if style.isObject, let args = style.forProperty("args").toArray() as? [Double],
               let stops = style.forProperty("stops").toArray() as? [[Any]] {
                let colors = stops.compactMap { ($0.last as? String).map { color($0).cgColor } }
                if let gradient = CGGradient(colorsSpace: CGColorSpaceCreateDeviceRGB(), colors: colors as CFArray, locations: nil) {
                    cg.saveGState()
                    cg.clip(to: rect)
                    let start = CGPoint(x: args[0], y: args[1])
                    if args.count == 6 {
                        cg.drawRadialGradient(gradient, startCenter: start, startRadius: args[2],
                                              endCenter: CGPoint(x: args[3], y: args[4]), endRadius: args[5], options: [])
                    } else {
                        cg.drawLinearGradient(gradient, start: start, end: CGPoint(x: args[2], y: args[3]), options: [])
                    }
                    cg.restoreGState()
                }
            } else { cg.fill(rect) }
            return
        }
        p.withUnsafeBufferPointer { path($0, from:0, to:p.count, stroke:stroke) }
    }

    func batch(_ p: UnsafeBufferPointer<Double>) {
        cg.setAlpha(1)
        cg.setLineDash(phase:0,lengths:[])
        cg.setLineJoin(.round)
        cg.setLineCap(.butt)
        var i = 0
        while i+8 <= p.count {
            let kind = p[i], end = i+8+Int(p[i+1])
            guard end <= p.count else { return }
            cg.setBlendMode(p[i+7] == 1 ? .plusLighter : .normal)
            if kind == 1 {
                cg.setStrokeColor(red:p[i+2],green:p[i+3],blue:p[i+4],alpha:p[i+5])
                cg.setLineWidth(p[i+6])
            } else {
                cg.setFillColor(red:p[i+2],green:p[i+3],blue:p[i+4],alpha:p[i+5])
            }
            if kind == 0 {
                cg.fill(CGRect(x:p[i+8], y:p[i+9], width:p[i+10], height:p[i+11]))
            } else { path(p, from:i+8, to:end, stroke:kind == 1) }
            i = end
        }
    }

    private func path(_ p: UnsafeBufferPointer<Double>, from:Int, to:Int, stroke:Bool) {
        // Long, overlapping wire paths are expensive when Core Graphics intersects
        // every segment with every other segment. Stroke in small batches instead.
        cg.beginPath()
        var split = from
        var i = from
        while i < to {
            switch p[i] {
            case 0:
                if stroke && i-split >= 36 {
                    cg.strokePath()
                    split = i
                }
                cg.move(to: CGPoint(x:p[i+1], y:p[i+2])); i += 3
            case 1: cg.addLine(to: CGPoint(x:p[i+1], y:p[i+2])); i += 3
            case 2:
                cg.addArc(center: CGPoint(x:p[i+1], y:p[i+2]), radius:p[i+3],
                          startAngle:p[i+4], endAngle:p[i+5], clockwise:false)
                i += 6
            case 3: cg.closePath(); i += 1
            case 4:
                cg.saveGState()
                cg.translateBy(x:p[i+1], y:p[i+2]); cg.rotate(by:p[i+5])
                cg.scaleBy(x:p[i+3], y:p[i+4])
                cg.addArc(center: .zero, radius:1, startAngle:p[i+6], endAngle:p[i+7], clockwise:false)
                cg.restoreGState()
                i += 8
            default: return
            }
        }
        if stroke { cg.strokePath() } else { cg.fillPath() }
    }
}

private struct FilmFrame: NSViewRepresentable {
    let library: ShowboxLibrary
    let film: ShowboxLibrary.Film
    let time: Double
    var pixels = 512

    final class Screen: NSView {
        var pending: FilmFrame?
        private var rendering = false
        private var image: CGImage?
        var lastFrame: FilmFrame?

        func drawNextFrame() {
            guard !rendering, let frame = pending else { return }
            pending = nil
            rendering = true
            DispatchQueue.global(qos:.userInitiated).async { [weak self] in
                let bitmap = frame.library.frame(frame.film, time:frame.time, pixels:frame.pixels)
                DispatchQueue.main.async { [weak self] in
                    guard let self else { return }
                    self.image = bitmap
                    self.needsDisplay = true
                    self.rendering = false
                    self.drawNextFrame()
                }
            }
        }

        override func draw(_ dirtyRect: NSRect) {
            guard let image, let cg = NSGraphicsContext.current?.cgContext else { return }
            cg.draw(image, in:bounds)
        }
    }

    func makeNSView(context: Context) -> Screen { Screen() }
    func updateNSView(_ view: Screen, context: Context) {
        if let last = view.lastFrame, last.library === library, last.film.stil == film.stil,
           last.time == time && last.pixels == pixels { return }
        view.lastFrame = self
        view.pending = self
        view.drawNextFrame()
    }
}

private enum ShowboxSection: String, CaseIterable {
    case story = "Story", program = "Programm", films = "Filme", help = "Hilfe", news = "News", extras = "Extras"
    init(_ key: String) {
        self = Self.allCases.first { $0.rawValue.lowercased() == key.lowercased() || String(describing:$0) == key.lowercased() } ?? .story
    }
}

struct Showbox: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduced
    @Environment(\.scenePhase) private var phase
    @StateObject private var library = ShowboxLibrary()
    @State private var section: ShowboxSection
    @State private var chapter = 1
    @State private var topic = 0
    @State private var question = 0
    @State private var autoplay = true
    @State private var shuffle = false
    @State private var storyRunning = true
    @State private var storyTime = 0.0
    @State private var filmRunning = true
    @State private var filmTime = 0.0
    @State private var filmPosition = 0
    @State private var order: [Int] = []
    @State private var hasContinuation = false
    @State private var supplementary: [ShowboxLibrary.Topic] = []
    private let sidebar: Bool
    private let programSide: String
    private let names = ["KiraBridge", "ThreadDesk", "KirOS", "TollGate", "4AllPass",
                         "Agent Authority", "BlockDesign", "Kira Audio MIDI Studio", "KirasShowbox"]

    init(section: String, sidebar: Bool = false) {
        let start = ShowboxSection(section)
        self.sidebar = sidebar
        programSide = sidebar && start == .films ? "rechts" : "links"
        _section = State(initialValue: start)
    }

    private var topics: [ShowboxLibrary.Topic] {
        guard library.chapters.indices.contains(chapter) else { return [] }
        return library.chapters[chapter].topics + (chapter == 1 ? supplementary : [])
    }

    private var pairs: [[String]] { topics.indices.contains(topic) ? topics[topic].pairs : [] }
    private var pair: [String] { pairs.indices.contains(question) ? pairs[question] : ["", ""] }
    private var duration: Double { 4.8 + Double(pair[1].utf16.count) * 0.061 }
    private var storyRoot: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/KirasShowbox")
    }

    private func readContinuation() {
        guard !ShowboxLibrary.isolated,
              let file = try? FileHandle(forReadingFrom: storyRoot.appendingPathComponent("threaddesk")) else { return }
        defer { try? file.close() }
        guard let data = try? file.read(upToCount: 37), (1...36).contains(data.count),
              let token = String(data:data, encoding:.ascii), token.allSatisfy({ $0.isHexDigit || $0 == "-" }) else { return }
        hasContinuation = true
    }

    private func nextTopic() {
        guard !topics.isEmpty else { return }
        let choices = topics.indices.filter { $0 != topic }
        topic = shuffle ? (choices.randomElement() ?? 0) : (topic+1) % topics.count
        question = 0; storyTime = 0; storyRunning = true
    }

    private func nextQuestion(automatic: Bool) {
        if question+1 < pairs.count { question += 1; storyTime = 0; return }
        // Only the full player owns the cross-app handoff. Two embedded
        // players may finish the same chapter independently.
        if !sidebar && chapter == 1 && topic == 0 && !ShowboxLibrary.isolated {
            try? FileManager.default.createDirectory(at: storyRoot, withIntermediateDirectories: true)
            try? Data(UUID().uuidString.utf8).write(to: storyRoot.appendingPathComponent("kiros"), options: .atomic)
        }
        if automatic && autoplay {
            if topic+1 == topics.count && !shuffle { storyRunning = false; section = .films }
            else { nextTopic() }
        } else { storyRunning = false; storyTime = duration }
    }

    private func skipFilm(_ direction: Int) {
        guard !order.isEmpty else { return }
        if filmPosition + direction == order.count {
            let previous = order[filmPosition]
            order.shuffle()
            if order.first == previous && order.count > 1 { order.swapAt(0,1) }
            filmPosition = 0
        } else { filmPosition = (filmPosition + direction + order.count) % order.count }
        filmTime = 0
    }

    private var story: some View {
        VStack(spacing: 16) {
            HStack {
                Picker("Kapitel", selection: Binding(get: { chapter }, set: {
                    chapter = $0; topic = 0; question = 0; storyTime = 0
                })) {
                    ForEach(names.indices, id:\.self) { i in Text("\(i+1) · \(names[i])").tag(i) }
                }
                Picker("Thema", selection: Binding(get: { topic }, set: {
                    topic = $0; question = 0; storyTime = 0
                })) {
                    ForEach(topics.indices, id:\.self) { i in Text(topics[i].title).tag(i) }
                }
            }
            if pairs.isEmpty { Text("Story nicht verfügbar.") }
            else {
                VStack(spacing: 20) {
                    HStack {
                        Text("\(names[chapter]) · \(question+1) / \(pairs.count)")
                        Spacer()
                        if chapter == 1 && hasContinuation { Text("Fortsetzung") }
                        Text("Danach → " + names[(chapter+1) % names.count])
                    }.foregroundColor(.white.opacity(0.7))
                    Spacer()
                    Text(verbatim:pair[0]).font(.title.bold()).foregroundColor(.white)
                    GeometryReader { area in
                        Capsule().fill(.white.opacity(0.16)).frame(height: 2)
                        Circle().fill(.mint).frame(width: 10, height: 10)
                            .offset(x: (area.size.width-10) * (reduced ? 1 : min(1,storyTime/2.85)), y: -4)
                    }.frame(height: 8)
                    Text(verbatim: pair[1]).font(.title3).foregroundColor(.white)
                        .opacity(reduced || storyTime >= 2.85 ? 1 : 0)
                    Spacer()
                    ProgressView(value:min(storyTime,duration),total:duration)
                }
                .padding(28).multilineTextAlignment(.center).frame(maxWidth:.infinity, maxHeight:.infinity)
                .background(LinearGradient(colors:[.indigo.opacity(0.85),.black], startPoint:.topLeading,
                                           endPoint:.bottomTrailing), in:RoundedRectangle(cornerRadius:14))
                HStack {
                    Button { question -= 1; storyTime = 0 } label: { Label("Vorherige Frage",systemImage:"backward.end") }
                        .disabled(question == 0)
                    Button {
                        if storyTime >= duration { question = 0; storyTime = 0 }
                        storyRunning.toggle()
                    } label: { Label(storyRunning ? "Pause" : "Start",systemImage:storyRunning ? "pause.fill" : "play.fill") }
                    Button { nextQuestion(automatic:false) } label: { Label("Nächste Frage",systemImage:"forward.end") }
                        .disabled(storyTime >= duration)
                    Button("Next Show", action:nextTopic)
                    Toggle("Shuffle", isOn:$shuffle)
                    Toggle("Autoplay", isOn:$autoplay)
                }.labelStyle(.iconOnly)
                Text("Quelle · KirasShowbox / Family Story · \(topics.count) Shows").font(.caption).foregroundColor(.secondary)
            }
        }
    }

    @ViewBuilder private var films: some View {
        if order.indices.contains(filmPosition) {
            let film = library.films[order[filmPosition]]
            HStack(spacing: 20) {
                FilmFrame(library:library, film:film, time:reduced ? -1 : filmTime.truncatingRemainder(dividingBy:6)/6)
                    .aspectRatio(1, contentMode:.fit)
                    .clipShape(RoundedRectangle(cornerRadius:10))
                VStack(alignment:.leading, spacing:14) {
                    Text("\(film.produkt) · \(filmPosition+1)/\(order.count)").foregroundColor(.secondary)
                    Text(film.titel).font(.title2.bold())
                    Text(film.text).fixedSize(horizontal:false, vertical:true)
                    ProgressView(value:min(60,filmTime), total:60)
                    HStack {
                        Button { skipFilm(-1) } label: { Label("Vorheriger Film", systemImage:"backward.end") }
                        Button { filmRunning.toggle() } label: {
                            Label(filmRunning ? "Film anhalten" : "Film abspielen", systemImage:filmRunning ? "pause.fill" : "play.fill")
                        }
                        Button { skipFilm(1) } label: { Label("Nächster Film",systemImage:"forward.end") }
                        Text("\(Int(filmTime)) / 60 s").monospacedDigit()
                    }.labelStyle(.iconOnly)
                    Text("Quelle · KirasShowbox · \(film.stil)").font(.caption).foregroundColor(.secondary)
                }.frame(width:245, alignment:.leading)
            }
        } else { Text("Keine Filme verfügbar.") }
    }

    private var compact: some View {
        VStack(spacing: 8) {
            HStack(spacing: 5) {
                Text("Showbox").font(.headline)
                Picker("Bereich", selection: $section) {
                    ForEach(ShowboxSection.allCases, id:\.self) { Text($0.rawValue).tag($0) }
                }.labelsHidden().pickerStyle(.menu)
                if section == .story || section == .films {
                    let playing = section == .story ? storyRunning : filmRunning
                    Button {
                        if section == .films { filmRunning.toggle() }
                        else {
                            if storyTime >= duration { question = 0; storyTime = 0 }
                            storyRunning.toggle()
                        }
                    } label: {
                        Label(playing ? "Pause" : "Start", systemImage: playing ? "pause.fill" : "play.fill")
                    }
                    .labelStyle(.iconOnly).help(playing ? "Pause" : "Start")
                    .disabled(section == .story ? pairs.isEmpty : order.isEmpty)
                }
            }
            Divider()
            switch section {
            case .help: ShowboxHelp(sidebar: true)
            case .news: ShowboxNews()
            default:
                ScrollView {
                    VStack(spacing: 8) {
                        switch section {
                        case .story: compactStory
                        case .films: compactFilm
                        case .extras: ShowboxExtras(sidebar: true)
                        case .program: ShowboxProgram(sidebar: true, initialSide: programSide)
                        default: EmptyView()
                        }
                    }.frame(maxWidth: .infinity).padding(.horizontal, 2)
                }.id(section)
            }
        }
        .controlSize(.small).padding(8)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
    }

    @ViewBuilder private var compactStory: some View {
        Menu {
            ForEach(names.indices, id:\.self) { i in
                Button(names[i]) { chapter = i; topic = 0; question = 0; storyTime = 0 }
            }
        } label: { Text(names[chapter]).lineLimit(1) }.help("Kapitel")
        if topics.indices.contains(topic) {
            Menu {
                ForEach(topics.indices, id:\.self) { i in
                    Button(topics[i].title) { topic = i; question = 0; storyTime = 0 }
                }
            } label: { Text(topics[topic].title).lineLimit(1) }.help("Thema")
        }
        if pairs.isEmpty { Text("Story nicht verfügbar.") }
        else {
            VStack(spacing: 10) {
                Text(verbatim: pair[0]).font(.headline)
                Divider().overlay(Color.mint.opacity(0.7))
                Text(verbatim: pair[1]).opacity(reduced || !storyRunning || storyTime >= 2.85 ? 1 : 0)
                ProgressView(value: min(storyTime, duration), total: duration).tint(.mint)
            }
            .fixedSize(horizontal: false, vertical: true)
            .foregroundStyle(.white).multilineTextAlignment(.center).padding(12)
            .frame(maxWidth: .infinity, minHeight: 140)
            .background(LinearGradient(colors: [.indigo.opacity(0.8), .black], startPoint: .topLeading,
                                       endPoint: .bottomTrailing), in: RoundedRectangle(cornerRadius: 10))
            HStack {
                Button { question -= 1; storyTime = 0 } label: { Label("Vorherige Frage", systemImage: "backward.end") }
                    .disabled(question == 0)
                Text("\(question + 1) / \(pairs.count)").monospacedDigit()
                Button { nextQuestion(automatic: false) } label: { Label("Nächste Frage", systemImage: "forward.end") }
                    .disabled(storyTime >= duration)
                Button(action: nextTopic) { Label("Nächstes Thema", systemImage: "forward.end.alt") }
                    .help("Nächstes Thema")
            }.labelStyle(.iconOnly)
            HStack {
                Toggle("Shuffle", isOn: $shuffle)
                Toggle("Autoplay", isOn: $autoplay)
            }
            if chapter == 1 && hasContinuation { Text("Fortsetzung").foregroundStyle(.secondary) }
        }
    }

    @ViewBuilder private var compactFilm: some View {
        if order.indices.contains(filmPosition) {
            let film = library.films[order[filmPosition]]
            FilmFrame(library: library, film: film, time: reduced ? -1 : filmTime.truncatingRemainder(dividingBy: 6)/6,
                      pixels: 352)
                .aspectRatio(1, contentMode: .fit).clipShape(RoundedRectangle(cornerRadius: 10))
            ProgressView(value: min(60, filmTime), total: 60)
            HStack {
                Button { skipFilm(-1) } label: { Label("Vorheriger Film", systemImage: "backward.end") }
                Text("\(filmPosition + 1) / \(order.count)").monospacedDigit()
                Button { skipFilm(1) } label: { Label("Nächster Film", systemImage: "forward.end") }
            }.labelStyle(.iconOnly)
            Text(film.titel).font(.headline).multilineTextAlignment(.center)
            Text(film.text).fixedSize(horizontal: false, vertical: true)
            Text(film.produkt).font(.caption).foregroundStyle(.secondary)
        } else { Text("Keine Filme verfügbar.") }
    }

    private var full: some View {
        VStack(spacing: 16) {
            HStack {
                Text("Showbox").font(.title2.bold())
                Picker("Bereich", selection:$section) {
                    ForEach(ShowboxSection.allCases, id:\.self) { tab in Text(tab.rawValue).tag(tab) }
                }.labelsHidden().pickerStyle(.segmented)
                Button("Schließen") { dismiss() }.keyboardShortcut(.cancelAction)
            }
            Group {
                switch section {
                case .story: story
                case .films: films
                case .extras: ShowboxExtras()
                case .program: ShowboxProgram()
                case .news: ShowboxNews()
                case .help: ShowboxHelp()
                }
            }.frame(maxWidth:.infinity, maxHeight:.infinity)
        }
        .padding(18).frame(width:760,height:548)
    }

    private var playing: ShowboxSection? {
        guard phase == .active else { return nil }
        if section == .story && storyRunning && !pairs.isEmpty { return .story }
        if section == .films && filmRunning && !order.isEmpty { return .films }
        return nil
    }

    var body: some View {
        Group {
            if sidebar { compact } else { full }
        }
        .onAppear {
            if order.isEmpty { order = library.films.indices.shuffled() }
            if reduced { storyRunning = false; autoplay = false; filmRunning = false }
            readContinuation()
        }
        .onChange(of: reduced) { if $0 { filmRunning = false; storyRunning = false; autoplay = false } }
        .task(id: playing) {
            guard let channel = playing else { return }
            let interval: UInt64 = sidebar ? (channel == .story ? 150_000_000 : 80_000_000) : 50_000_000
            var previousTick = ProcessInfo.processInfo.systemUptime
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: interval)
                guard !Task.isCancelled, playing == channel else { return }
                let now = ProcessInfo.processInfo.systemUptime
                let delta = min(0.3, now-previousTick)
                previousTick = now
                if channel == .story {
                    storyTime += delta
                    if storyTime >= duration { nextQuestion(automatic:true) }
                } else {
                    filmTime += delta
                    if filmTime >= 60 { skipFilm(1) }
                }
            }
        }
        .task(id: section == .story) {
            guard section == .story, supplementary.isEmpty, !ShowboxLibrary.isolated else { return }
            let url = "https://raw.githubusercontent.com/landjunge/KirasShowbox/main/stories/threaddesk/de.json"
            guard let bytes = try? await ShowboxRequest.load(url, limit:65536),
                  let data = try? JSONSerialization.jsonObject(with:bytes) as? [String:Any],
                  library.scene.objectForKeyedSubscript("validPack")?.call(withArguments:[data,"threaddesk","de"])?.toBool() == true,
                  let list = data["shows"], let payload = try? JSONSerialization.data(withJSONObject:list),
                  let shows = try? JSONDecoder().decode([ShowboxLibrary.Topic].self, from:payload) else { return }
            supplementary = shows
        }
    }
}

private final class ShowboxRequest: NSObject, URLSessionTaskDelegate {
    static var base: String {
        let custom = ProcessInfo.processInfo.environment["THREADDESK_SHOWBOX_BASE_URL"]
        let url = custom ?? "https://v2202608211799501333.goodsrv.de/showbox/v1/"
        return url.hasSuffix("/") ? url : url + "/"
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }

    static func load(_ address: String, limit: Int) async throws -> Data {
        guard !ShowboxLibrary.isolated, let url = URL(string: address), url.user == nil, url.password == nil,
              url.scheme == "https" || (url.scheme == "http" && ["127.0.0.1","localhost","[::1]"].contains(url.host)) else {
            throw URLError(.unsupportedURL)
        }
        let config = URLSessionConfiguration.ephemeral
        config.httpCookieStorage = nil
        config.urlCredentialStorage = nil
        config.timeoutIntervalForResource = 15
        let session = URLSession(configuration:config, delegate:ShowboxRequest(), delegateQueue:nil)
        defer { session.invalidateAndCancel() }
        let (bytes,response) = try await session.bytes(from:url)
        guard (response as? HTTPURLResponse)?.statusCode == 200,
              response.expectedContentLength <= limit else { throw URLError(.badServerResponse) }
        var result = Data()
        for try await byte in bytes {
            guard result.count < limit else { throw URLError(.dataLengthExceedsMaximum) }
            result.append(byte)
        }
        return result
    }
}

private struct ShowboxHelp: View {
    var sidebar = false
    private struct Guide: Decodable {
        let stand, quelle, kurz: String
        let gruppen: [Group]
        struct Group: Decodable { let titel: String; let eintraege: [Entry] }
        struct Entry: Decodable {
            let name, zweck, bedienung, ergebnis: String
            let beleg, hinweis, ort: String?
            let knoepfe: [String]?
        }
    }
    @State private var search = ""
    @State private var active = false
    @State private var focused = ""
    private let guide = try? JSONDecoder().decode(Guide.self, from:Data(contentsOf:
        ShowboxLibrary.resources.appendingPathComponent("threaddesk.json")))

    var body: some View {
        VStack {
            let controls = sidebar ? AnyLayout(VStackLayout(alignment: .leading)) : AnyLayout(HStackLayout())
            controls {
                TextField("Hilfe durchsuchen",text:$search)
                Toggle("Aktivhilfe",isOn:$active)
            }
            if let guide {
                let entries = guide.gruppen.flatMap { $0.eintraege }.filter {
                    search.isEmpty || [$0.name,$0.zweck,$0.bedienung,$0.ergebnis,($0.knoepfe ?? []).joined(separator:" ")]
                        .joined(separator:" ").localizedCaseInsensitiveContains(search)
                }
                Text(guide.kurz).foregroundColor(.secondary)
                if entries.isEmpty { Text("Kein passender Eintrag.") }
                List(entries, id:\.name) { entry in
                    VStack(alignment:.leading,spacing:4) {
                        Text(entry.name).font(.headline)
                        Text(entry.zweck)
                        if !active || focused == entry.name {
                            Text("Bedienung · " + entry.bedienung)
                            Text("Ergebnis · " + entry.ergebnis)
                            if let note = entry.hinweis { Text(note) }
                            if let source = entry.beleg { Text("Quelle · " + source).font(.caption).foregroundColor(.secondary) }
                        }
                    }.frame(maxWidth:.infinity,alignment:.leading).contentShape(Rectangle())
                        .onHover { if $0 { focused = entry.name } }
                        .onTapGesture { focused = entry.name }
                }
                Text("Geprüfter Stand · \(guide.stand) · \(guide.quelle)").font(.caption).foregroundColor(.secondary)
            } else { Text("Hilfe nicht verfügbar.") }
        }
    }
}

private struct ShowboxNews: View {
    private struct Feed: Decodable {
        let meldungen: [Item]
        struct Item: Decodable { let datum, produkt, titel, text, quelle: String }
    }
    @State private var feed: Feed?
    @State private var online = false
    private func parse(_ bytes: Data) -> Feed? {
        guard let value = try? JSONDecoder().decode(Feed.self,from:bytes),
              value.meldungen.allSatisfy({ item in
                  guard let url = URL(string:item.quelle) else { return false }
                  return url.scheme == "https" && url.host == "github.com" && url.user == nil &&
                      item.datum.range(of:#"^\d{4}-\d{2}-\d{2}$"#, options:.regularExpression) != nil
              }) else { return nil }
        return value
    }

    var body: some View {
        VStack {
            Text("Stand des Quellcodes · \(online ? "Online" : "Mitgelieferte Ausgabe") · Veröffentlichte Installer können älter sein.")
                .foregroundColor(.secondary)
            if let feed {
                List(feed.meldungen.sorted { $0.datum > $1.datum },id:\.quelle) { item in
                    VStack(alignment:.leading,spacing:5) {
                        Text("\(item.datum) · \(item.produkt) · \(item.titel)").font(.headline)
                        Text(verbatim:item.text)
                        if ShowboxLibrary.isolated { Text(item.quelle).font(.caption) }
                        else if let url = URL(string:item.quelle) { Link("Quelle · \(item.quelle)", destination:url).font(.caption) }
                    }.padding(.vertical,4)
                }
            } else { Text("News nicht verfügbar.") }
        }
        .task {
            if let data = try? Data(contentsOf:ShowboxLibrary.resources.appendingPathComponent("family-news.json")) {
                feed = parse(data)
            }
            if let data = try? await ShowboxRequest.load(ShowboxRequest.base+"family-news.json",limit:1_048_576),
               let live = parse(data) { feed = live; online = true }
        }
    }
}

private struct ShowboxExtras: View {
    @Environment(\.scenePhase) private var phase
    var sidebar = false
    private struct Weather: Decodable {
        let current: Reading
        struct Reading: Decodable { let time: String; let temperature_2m: Double }
    }
    @State private var weather = ""
    @State private var music = ""
    @State private var player: AVPlayer?

    var body: some View {
        VStack(spacing:18) {
            TimelineView(.periodic(from: .now, by: 1)) { moment in
                Text(moment.date.formatted(date:.omitted,time:.standard)).font(.system(size: sidebar ? 30 : 48)).monospacedDigit().lineLimit(1).minimumScaleFactor(0.7)
            }
            Button("Eigene MP3 abspielen") {
                guard !ShowboxLibrary.isolated else { return }
                let panel = NSOpenPanel()
                panel.allowedContentTypes = [.mp3]
                guard panel.runModal() == .OK, let url = panel.url, url.isFileURL else { return }
                player?.pause()
                music = url.lastPathComponent
                player = AVPlayer(url:url)
                player?.play()
            }
            Text(music.isEmpty ? "Die Datei bleibt auf diesem Gerät." : music).foregroundColor(.secondary)
            if let player { VideoPlayer(player:player).frame(width:sidebar ? nil : 430,height:100) }
            Divider()
            Button("Wetter Berlin abrufen") {
                Task {
                    weather = "Wird geladen …"
                    let url = "https://api.open-meteo.com/v1/forecast?latitude=52.52&longitude=13.405&current=temperature_2m&timezone=Europe%2FBerlin"
                    guard let data = try? await ShowboxRequest.load(url,limit:65536),
                          let report = try? JSONDecoder().decode(Weather.self,from:data) else {
                        weather = "Wetter nicht verfügbar."; return
                    }
                    weather = "\(report.current.temperature_2m) °C · \(report.current.time.suffix(5)) Berlin"
                }
            }.help("Sendet eine Anfrage an open-meteo.com.")
            Text(weather)
            if ShowboxLibrary.isolated { Text("Quelle · Open-Meteo") }
            else { Link("Quelle · Open-Meteo",destination:URL(string:"https://open-meteo.com/")!) }
        }.onDisappear { player?.pause() }
        .onChange(of: phase) { if sidebar && $0 != .active { player?.pause() } }
    }
}

final class ShowboxCampaign {
    struct Layer: Decodable {
        let typ: String
        let text, medium: String?
        let start, end, fadeIn, fadeOut: Double

        func opacity(at time: Double) -> Double {
            guard time >= start, time < end else { return 0 }
            if fadeIn > 0 && time < start + fadeIn { return (time-start)/fadeIn }
            if fadeOut > 0 && time > end - fadeOut { return (end-time)/fadeOut }
            return 1
        }
    }

    struct Project: Decodable {
        let kampagne, version: String
        let dauer_ms: Double
        let wiederholen: Bool
        let ebenen: [Layer?]
        let medien: [String:Medium]
        struct Medium: Decodable { let bytes: Int; let sha256: String }
    }

    let project: Project
    let directory: URL
    let publication: Int
    let hash: String
    init(project: Project, publication: Int, hash: String) throws {
        let temporary: URL
        if let root = ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"] {
            guard root.hasPrefix("/"), root != "/" else { throw CocoaError(.fileNoSuchFile) }
            temporary = URL(fileURLWithPath:root)
        } else { temporary = FileManager.default.temporaryDirectory }
        directory = temporary.appendingPathComponent(UUID().uuidString)
        self.project = project
        self.publication = publication
        self.hash = hash
        try FileManager.default.createDirectory(at:directory.appendingPathComponent("medien"),
            withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
    }
    deinit { try? FileManager.default.removeItem(at:directory) }

    private static func digest(_ data: Data) -> String {
        SHA256.hash(data:data).map { String(format:"%02x",$0) }.joined()
    }

    // List names or stream one validated file into memory. Never unpack paths to disk.
    private static func zip(_ url: URL, file: String?, limit: Int) throws -> Data {
        guard url.isFileURL, let bytes = try url.resourceValues(forKeys:[.fileSizeKey]).fileSize,
              (22...42_991_616).contains(bytes) else { throw CocoaError(.fileReadCorruptFile) }
        let task = Process(), pipe = Pipe()
        task.executableURL = URL(fileURLWithPath:"/usr/bin/unzip")
        task.arguments = file.map { ["-p",url.path,$0] } ?? ["-Z1",url.path]
        task.environment = ["PATH":"/usr/bin:/bin"]
        task.standardInput = FileHandle.nullDevice
        task.standardError = FileHandle.nullDevice
        task.standardOutput = pipe
        try task.run()
        let input = pipe.fileHandleForReading
        defer { try? input.close(); task.waitUntilExit() }
        var result = Data()
        while let chunk = try input.read(upToCount:65536), !chunk.isEmpty {
            guard result.count + chunk.count <= limit else { throw CocoaError(.fileReadTooLarge) }
            result.append(chunk)
        }
        task.waitUntilExit()
        guard task.terminationStatus == 0 else { throw CocoaError(.fileReadCorruptFile) }
        return result
    }

    static func load(_ side: String, archive: URL?, resources: URL = ShowboxLibrary.resources) async throws -> ShowboxCampaign {
        let invalid = CocoaError(.fileReadCorruptFile)
        guard ["links","rechts"].contains(side), let js = JSContext() else { throw invalid }
        // Use the same channel, path, byte and timing checks as the original player.
        let validators = ShowboxLibrary.source("showbox",in:resources).components(separatedBy:"function comparePublication")[0]
        js.evaluateScript(validators + """
        function check(data, side, pointer) {
            const source = JSON.parse(data);
            if (!pointer) {
                requireValue(matches(source.kampagne, ID) && matches(source.version, VERSION), "Invalid project");
                pointer={app:"threaddesk",seite:side,kampagne:source.kampagne,version:source.version};
            }
            return JSON.stringify(validateProject(source, pointer));
        }
        """)
        let bytes: Data
        var root = "", entries: [String] = []
        var pointer: [String:Any]?
        if let archive {
            if let root = ProcessInfo.processInfo.environment["TD_SWIFT_TEST_HOME"] {
                let allowed = URL(fileURLWithPath:root).resolvingSymlinksInPath().path + "/"
                guard root.hasPrefix("/"), root != "/", archive.resolvingSymlinksInPath().path.hasPrefix(allowed)
                else { throw CocoaError(.fileReadNoPermission) }
            }
            let listing = try zip(archive,file:nil,limit:32768)
            entries = String(decoding:listing,as:UTF8.self).split(separator:"\n").map(String.init)
                .filter { !$0.hasSuffix("/") && !$0.hasPrefix("__MACOSX/") && !$0.hasSuffix(".DS_Store") }
            let projects = entries.filter { $0.range(of:#"^([a-zA-Z0-9._ -]+/)?projekt\.json$"#,options:.regularExpression) != nil }
            guard projects.count == 1, let name = projects.first, entries.count <= 128,
                  Set(entries).count == entries.count, !name.contains("..") else { throw invalid }
            root = String(name.dropLast("projekt.json".count))
            bytes = try zip(archive,file:name,limit:65536)
        } else {
            let channel = ShowboxRequest.base + "threaddesk/" + side + "/"
            let data = try await ShowboxRequest.load(channel+"current.json",limit:8192)
            guard let obj = try JSONSerialization.jsonObject(with:data) as? [String:Any],
                  js.objectForKeyedSubscript("validatePointer")?.call(withArguments:[obj,"threaddesk",side])?.isObject == true,
                  let path = obj["paket"] as? String else { throw invalid }
            pointer = obj
            root = channel + path
            bytes = try await ShowboxRequest.load(root+"projekt.json",limit:65536)
            guard digest(bytes) == obj["sha256"] as? String else { throw invalid }
        }
        guard let input = String(data:bytes,encoding:.utf8) else { throw invalid }
        let source = archive == nil ? input : input.replacingOccurrences(of:"\"Medien/",with:"\"medien/")
        guard let output = js.objectForKeyedSubscript("check")?.call(withArguments:[source,side,pointer as Any? ?? NSNull()])?.toString(),
              let project = try? JSONDecoder().decode(Project.self,from:Data(output.utf8)),
              archive == nil || entries.count == project.medien.count+1 else { throw invalid }
        let campaign = try ShowboxCampaign(project:project,publication:pointer?["veroeffentlichung"] as? Int ?? 0,hash:digest(bytes))
        for (path, record) in project.medien {
            try Task.checkCancellation()
            let data: Data
            if let archive {
                let name = root + path
                let capitalized = root + path.replacingOccurrences(of:"medien/",with:"Medien/")
                guard entries.contains(name) || entries.contains(capitalized) else { throw invalid }
                data = try zip(archive,file:entries.contains(name) ? name : capitalized,limit:record.bytes)
            } else {
                data = try await ShowboxRequest.load(root+path,limit:record.bytes)
            }
            guard data.count == record.bytes, digest(data) == record.sha256 else { throw invalid }
            if path.hasSuffix(".mp4") {
                guard data.dropFirst(4).prefix(4).elementsEqual("ftyp".utf8) else { throw invalid }
            } else {
                guard data.count >= 24, data.prefix(16).elementsEqual([137,80,78,71,13,10,26,10,0,0,0,13,73,72,68,82]),
                      [16,20].allSatisfy({ start in
                          (1...4096).contains(data[start..<start+4].reduce(0) { $0*256 + Int($1) })
                      }) else { throw invalid }
            }
            try data.write(to:campaign.directory.appendingPathComponent(path))
        }
        return campaign
    }
}

private struct CampaignLayer: View {
    let source: ShowboxCampaign
    let layer: ShowboxCampaign.Layer
    let time: Double
    let running: Bool
    let muted: Bool
    @State private var movie: AVPlayer?
    @State private var image: NSImage?

    private var active: Bool { time >= layer.start && time < layer.end && running }
    private func sync() {
        guard let movie else { return }
        movie.isMuted = muted
        if active {
            movie.seek(to:CMTime(seconds:max(0,time-layer.start)/1000,preferredTimescale:600))
            movie.play()
        } else { movie.pause() }
    }

    var body: some View {
        Group {
            if let text = layer.text, layer.typ == "text" {
                Text(verbatim:text).font(.title2.bold()).multilineTextAlignment(.center).foregroundColor(.white).padding()
            } else if let image { Image(nsImage:image).resizable().scaledToFit() }
            else if let movie { VideoPlayer(player:movie).allowsHitTesting(false) }
        }
        .opacity(layer.opacity(at:time))
        .onAppear {
            guard let path = layer.medium else { return }
            let url = source.directory.appendingPathComponent(path)
            if layer.typ == "video" { movie = AVPlayer(url:url); sync() }
            else { image = NSImage(contentsOf:url) }
        }
        .onChange(of:active) { _ in sync() }
        .onChange(of:muted) { movie?.isMuted = $0 }
        .onDisappear { movie?.pause() }
    }
}

private struct ShowboxProgram: View {
    let sidebar: Bool
    @State private var side: String

    init(sidebar: Bool = false, initialSide: String = "links") {
        self.sidebar = sidebar
        _side = State(initialValue: initialSide)
    }
    @State private var selection = ""
    @State private var available: [String:[String:ShowboxCampaign]] = [:]
    @State private var loading = false
    @State private var running = false
    @State private var muted = true
    @State private var message = ""
    @State private var time = 0.0
    @State private var loop = 0
    @Environment(\.accessibilityReduceMotion) private var reduced
    @Environment(\.scenePhase) private var phase

    private var current: ShowboxCampaign? { available[side]?[selection] }
    private func load(_ archive: URL?) async {
        guard !loading else { return }
        let requested = side
        loading = true
        defer { loading = false }
        do {
            let package = try await ShowboxCampaign.load(requested,archive:archive)
            guard !Task.isCancelled, side == requested else { return }
            if archive == nil, let old = available[side]?[""] {
                guard package.publication > old.publication ||
                    (package.publication == old.publication && package.hash == old.hash) else { throw CocoaError(.fileReadCorruptFile) }
            }
            selection = archive == nil ? "" : package.project.kampagne
            available[side,default:[:]][selection] = package
            message = ""; time = 0; running = !reduced
        } catch { message = current == nil ? "Kampagne nicht verfügbar." : "Letzte gültige Kampagne bleibt sichtbar." }
    }

    var body: some View {
        VStack {
            let controls = sidebar ? AnyLayout(VStackLayout()) : AnyLayout(HStackLayout())
            controls {
                if !sidebar {
                    Picker("Seite",selection:$side) {
                        Text("Links").tag("links"); Text("Rechts").tag("rechts")
                    }.pickerStyle(.segmented).frame(width:178)
                } else { Text("Programm · " + side).font(.headline) }
                Picker("Kampagne",selection:$selection) {
                    Text("Automatisch").tag("")
                    ForEach((available[side] ?? [:]).keys.filter { !$0.isEmpty }.sorted(),id:\.self) { Text($0).tag($0) }
                }
                Button("ZIP importieren") {
                    guard !ShowboxLibrary.isolated else { return }
                    let panel = NSOpenPanel()
                    panel.allowedContentTypes = [.zip]
                    if panel.runModal() == .OK, let file = panel.url { Task { await load(file) } }
                }
                Button("Aktualisieren") { Task { await load(nil) } }
            }.disabled(loading)
            if !message.isEmpty { Text(message).foregroundColor(.secondary) }
            if loading { ProgressView() }
            if let current {
                let project = current.project
                ZStack {
                    Color.black
                    ForEach(project.ebenen.indices,id:\.self) { i in
                        if let layer = project.ebenen[i] {
                            CampaignLayer(source:current,layer:layer,time:time,running:running && phase == .active,muted:muted)
                        }
                    }
                }.id(current.hash + String(loop)).clipShape(RoundedRectangle(cornerRadius:10))
                    .frame(height: sidebar ? 180 : nil)
                controls {
                    Text("\(project.kampagne) · \(project.version)")
                    ProgressView(value:min(time,project.dauer_ms), total:project.dauer_ms)
                    Button(running ? "Anhalten" : "Abspielen") {
                        if time >= project.dauer_ms { time = 0; loop += 1 }
                        running.toggle()
                    }
                    Button("Stoppen") { running = false; time = 0; loop += 1 }
                    Button(muted ? "Ton einschalten" : "Ton ausschalten") { muted.toggle() }
                }
            } else { Spacer() }
        }
        .onChange(of:selection) { _ in time = 0; running = !reduced }
        .task(id:side) {
            selection = ""; time = 0; running = false
            if !ShowboxLibrary.isolated { await load(nil) }
        }
        .task(id:running && phase == .active) {
            guard running && phase == .active else { return }
            var last = ProcessInfo.processInfo.systemUptime
            while !Task.isCancelled, let project = current?.project {
                try? await Task.sleep(nanoseconds: sidebar ? 80_000_000 : 33_000_000)
                guard !Task.isCancelled else { break }
                let now = ProcessInfo.processInfo.systemUptime
                time += (now-last)*1000; last = now
                if time >= project.dauer_ms {
                    if project.wiederholen { time = 0; loop += 1 }
                    else { running = false; time = project.dauer_ms; break }
                }
            }
        }
    }
}
