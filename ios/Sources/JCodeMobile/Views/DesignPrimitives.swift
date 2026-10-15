import SwiftUI

/// Web-style gradient surface for one hero moment per screen (at most one per phone screen).
///
/// Composition: per-tone dark tinted base, two elliptical radial hues from the tone
/// (first hue top-left, second hue bottom-right), and a 28% `Theme.scrim`.
/// The layer drifts slowly (~32s, autoreverse, offset and scale only). Under Reduce Motion it is static.
/// Fixed colors from Theme and no fixed height, so Dynamic Type grows the tile.
/// White text is the caller's job. The tile always renders in the dark appearance, so theme
/// tokens inside it (text, scrim) keep the dark look in Light mode too.
///
/// Usage: `GradientTile(tone: .magenta) { Text("Status") }`
struct GradientTile<Content: View>: View {
    enum Tone {
        case magenta, violet, orange

        var hues: [Color] {
            return switch self {
            case .magenta: [Theme.graphMagenta, Theme.graphCoral]
            case .violet: [Theme.graphViolet, Theme.graphMagenta]
            case .orange: [Theme.graphOrange, Theme.graphCoral]
            }
        }

        var base: Color {
            return switch self {
            case .magenta: Theme.tileBaseMagenta
            case .violet: Theme.tileBaseViolet
            case .orange: Theme.tileBaseOrange
            }
        }
    }

    var tone: Tone = .magenta
    @ViewBuilder var content: Content

    var body: some View {
        let hues = tone.hues
        content
            .padding(24)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background {
                TileAmbientLayer(base: tone.base, primary: hues[0], secondary: hues[1])
            }
            .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous))
            .environment(\.colorScheme, .dark)
    }
}

/// Base, two ellipses and scrim. Oversized by 40pt on each side so the drift never exposes an edge.
private struct TileAmbientLayer: View {
    let base: Color
    let primary: Color
    let secondary: Color
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var drifted = false

    var body: some View {
        let moving = drifted && !reduceMotion
        ZStack {
            base
            EllipticalGradient(
                colors: [primary, primary.opacity(0)],
                center: UnitPoint(x: 0.3, y: 0.3),
                startRadiusFraction: 0,
                endRadiusFraction: 0.6
            )
            EllipticalGradient(
                colors: [secondary, secondary.opacity(0)],
                center: UnitPoint(x: 0.75, y: 0.75),
                startRadiusFraction: 0,
                endRadiusFraction: 0.6
            )
            Theme.scrim
        }
        .padding(-40)
        .offset(x: moving ? -18 : 0, y: moving ? 12 : 0)
        .scaleEffect(moving ? 1.08 : 1)
        .animation(reduceMotion ? nil : .easeInOut(duration: 32).repeatForever(autoreverses: true), value: drifted)
        .onAppear { drifted = true }
        .accessibilityHidden(true)
    }
}

/// Small uppercase tracked label (11pt medium, +0.9 tracking). Secondary text by default.
/// Pass `color: Theme.textPrimary` for eyebrows on a `GradientTile`.
///
/// Usage: `Eyebrow("Jcode / Operations")`
struct Eyebrow: View {
    let text: String
    var color: Color = Theme.textSecondary

    init(_ text: String, color: Color = Theme.textSecondary) {
        self.text = text
        self.color = color
    }

    var body: some View {
        Text(text.uppercased())
            .modifier(Theme.eyebrow)
            .foregroundStyle(color)
    }
}

/// 8pt dot. Active = accent with a 1.6s repeating ring pulse. Inactive = neutral `Theme.dotIdle`, no pulse.
/// The pulse follows `active` changes after appear and stops when it goes false.
/// Reduce Motion gives a static dot. Hidden from VoiceOver unless `accessibilityLabel` is set.
/// Usually the status text next to it carries the meaning.
///
/// Usage: `HStack { LiveDot(active: isLive); Text("live") }`
struct LiveDot: View {
    var active: Bool = true
    var accessibilityLabel: String? = nil
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var pulsing = false

    var body: some View {
        let animate = active && !reduceMotion
        ZStack {
            Circle()
                .stroke(Theme.accent, lineWidth: 1)
                .frame(width: 8, height: 8)
                .scaleEffect(pulsing ? 2.4 : 1)
                .opacity(animate ? (pulsing ? 0 : 0.8) : 0)
            Circle()
                .fill(active ? Theme.accent : Theme.dotIdle)
                .frame(width: 8, height: 8)
        }
        .frame(width: 8, height: 8)
        .onChange(of: animate, initial: true) { _, on in
            // Reset without animation, then start the repeat on the next pass so a
            // re-activated dot restarts its pulse from the beginning.
            var reset = Transaction()
            reset.disablesAnimations = true
            withTransaction(reset) { pulsing = false }
            guard on else { return }
            DispatchQueue.main.async {
                withAnimation(.easeOut(duration: 1.6).repeatForever(autoreverses: false)) {
                    pulsing = true
                }
            }
        }
        .accessibilityHidden(accessibilityLabel == nil)
        .accessibilityLabel(accessibilityLabel ?? "")
    }
}

/// Nested panel inside a `PanelCard`: `surfaceElevated`, `Radius.medium`, padding 12. No border (per contract).
///
/// Usage: `NestedCard { Text("Provider usage") }`
struct NestedCard<Content: View>: View {
    @ViewBuilder var content: Content

    var body: some View {
        content
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                Theme.surfaceElevated,
                in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
            )
    }
}
