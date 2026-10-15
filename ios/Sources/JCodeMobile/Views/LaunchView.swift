import SwiftUI

/// Shown over the app until the API first answers. The mark sits exactly where the system
/// launch screen (`LaunchMark` on `LaunchBackground`) draws it, so the handoff is seamless.
struct LaunchView: View {
    @State private var slow = false

    var body: some View {
        ZStack {
            Theme.background.ignoresSafeArea()
            JCodeMark()
                .frame(width: 112, height: 112)
                .overlay(alignment: .bottom) {
                    if slow {
                        Text("Waiting for the jcode API…")
                            .font(Theme.sans(14))
                            .foregroundStyle(Theme.textSecondary)
                            .fixedSize()
                            .offset(y: 52)
                            .transition(.opacity)
                    }
                }
        }
        .ignoresSafeArea()
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Connecting to Jcode Cloud")
        .task {
            try? await Task.sleep(nanoseconds: 8_000_000_000)
            withAnimation(.easeOut(duration: 0.3)) { slow = true }
        }
    }
}

/// The jcode Cloud mark: a prompt chevron and a "j", drawn on a 1024-unit grid.
/// `heavy` thickens the strokes so the mark holds up at label sizes (under ~20 pt).
struct JCodeMark: View {
    var heavy = false

    var body: some View {
        let chevronWidth: CGFloat = heavy ? 110 : 84
        let stemWidth: CGFloat = heavy ? 120 : 96
        let dotRadius: CGFloat = heavy ? 74 : 58
        return Canvas { context, size in
            let scale = min(size.width, size.height) / 1024
            func point(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: x * scale, y: y * scale) }

            var chevron = Path()
            chevron.move(to: point(282, 410))
            chevron.addLine(to: point(412, 525))
            chevron.addLine(to: point(282, 640))
            context.stroke(chevron, with: .color(Theme.accent),
                style: StrokeStyle(lineWidth: chevronWidth * scale, lineCap: .round, lineJoin: .round))

            var stem = Path()
            stem.move(to: point(712, 420))
            stem.addLine(to: point(712, 690))
            stem.addQuadCurve(to: point(596, 806), control: point(712, 806))
            stem.addLine(to: point(560, 806))
            context.stroke(stem, with: .color(Theme.textPrimary),
                style: StrokeStyle(lineWidth: stemWidth * scale, lineCap: .round, lineJoin: .round))

            let dot = CGRect(
                x: (712 - dotRadius) * scale, y: (272 - dotRadius) * scale,
                width: dotRadius * 2 * scale, height: dotRadius * 2 * scale)
            context.fill(Path(ellipseIn: dot), with: .color(Theme.accent))
        }
        .accessibilityHidden(true)
    }
}
