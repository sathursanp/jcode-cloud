import SwiftUI

/// Jcode Cloud's compact, dark terminal palette.
enum Theme {
    static let background = Color(hex: 0x090909)
    static let surface = Color(hex: 0x141414)
    static let surfaceElevated = Color(hex: 0x1C1C1C)
    static let border = Color(hex: 0x262626)
    static let borderSoft = Color(hex: 0x1A1A1A)
    static let borderStrong = Color.white.opacity(0.14)
    static let mint = Color(hex: 0x0099FF)
    static let accent = Color(hex: 0x0099FF)
    static let cyan = Color(hex: 0x33ADFF)
    static let accentHover = Color(hex: 0x33ADFF)
    static let graphBlue = Color(hex: 0x6A4CF5)
    static let graphSky = Color(hex: 0xD44DF0)
    static let graphTeal = Color(hex: 0xFF7A3D)
    static let graphViolet = Color(hex: 0x6A4CF5)
    static let graphMagenta = Color(hex: 0xD44DF0)
    static let graphOrange = Color(hex: 0xFF7A3D)
    static let graphCoral = Color(hex: 0xFF5577)
    static let accentTint = Color(hex: 0x0099FF).opacity(0.15)
    static let mintTint = Color(hex: 0x0099FF).opacity(0.15)
    static let textPrimary = Color(hex: 0xFFFFFF)
    static let textSecondary = Color(hex: 0x999999)
    static let textTertiary = Color(hex: 0x666666)
    static let warning = Color(hex: 0xF7C873)
    static let error = Color(hex: 0xFF5577)
    static let success = Color(hex: 0x22C55E)

    static let mintGradient = LinearGradient(
        colors: [Color(hex: 0x33ADFF), Color(hex: 0x0099FF)],
        startPoint: .top,
        endPoint: .bottom
    )
    static let userBubble = LinearGradient(
        colors: [surfaceElevated, surfaceElevated],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )
    static let chrome = LinearGradient(
        colors: [Color.white.opacity(0.05), Color.white.opacity(0)],
        startPoint: .top,
        endPoint: .bottom
    )

    enum Radius {
        static let small: CGFloat = 6
        static let medium: CGFloat = 10
        static let large: CGFloat = 15
        static let bubble: CGFloat = 14
        static let pill: CGFloat = 999
        /// Usage pager cards (widget scale, above the panel's `large`).
        static let widget: CGFloat = 22
        /// Provider glyph tiles in the Usage pager.
        static let glyph: CGFloat = 7
    }

    static func sans(_ size: CGFloat, weight: Font.Weight = .regular) -> Font {
        .system(size: size, weight: weight, design: .default)
    }

    static func mono(_ size: CGFloat, weight: Font.Weight = .regular) -> Font {
        .system(size: size, weight: weight, design: .monospaced)
    }

    static func icon(_ size: CGFloat, weight: Font.Weight = .regular) -> Font {
        .system(size: size, weight: weight)
    }
}

extension Color {
    init(hex: UInt32) {
        self.init(
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255
        )
    }
}

struct CompactEdgePads: Equatable {
    var top: CGFloat = 0
    var bottom: CGFloat = 0

    init(safeArea: EdgeInsets) {
        top = safeArea.top < 24 ? 12 : 0
        bottom = safeArea.bottom > 0 ? 0 : 12
    }

    init() {}
}

private struct CompactEdgePadsKey: EnvironmentKey {
    static let defaultValue = CompactEdgePads()
}

extension EnvironmentValues {
    var compactEdgePads: CompactEdgePads {
        get { self[CompactEdgePadsKey.self] }
        set { self[CompactEdgePadsKey.self] = newValue }
    }
}

/// Top-level panel: `surface`, 1px `border`, `Radius.large`, padding 20, `Theme.Shadow.panel`.
/// No clipShape: a clip would also cut the background's shadow. The background shape already
/// has the rounded corners, and the overlay stroke matches it.
/// `PanelCard` is the contract name for the same view.
struct Card<Content: View>: View {
    @ViewBuilder var content: Content

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous)
        content
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background {
                shape.fill(Theme.surface).themeShadow(Theme.Shadow.panel)
            }
            .overlay {
                shape.stroke(Theme.border, lineWidth: 1)
            }
    }
}

typealias PanelCard<Content: View> = Card<Content>

extension Theme {
    /// Panel shadow spec. Apply with `.themeShadow(_:)`.
    struct ShadowStyle {
        let color: Color
        let radius: CGFloat
        let x: CGFloat
        let y: CGFloat
    }

    enum Shadow {
        static let panel = ShadowStyle(color: .black.opacity(0.4), radius: 1, x: 0, y: 1)
        static let float = ShadowStyle(color: .black.opacity(0.6), radius: 20, x: 0, y: 12)
    }

    /// Font plus tracking. Font alone cannot carry letter-spacing, so use `.modifier(Theme.heroDisplay)`.
    struct TypeStyle: ViewModifier {
        let size: CGFloat
        let weight: Font.Weight
        let tracking: CGFloat

        func body(content: Content) -> some View {
            content
                .font(Theme.sans(size, weight: weight))
                .tracking(tracking)
        }
    }

    static let heroDisplay = TypeStyle(size: 40, weight: .medium, tracking: -1.6)
    static let pageTitle = TypeStyle(size: 32, weight: .medium, tracking: -1.0)
    static let tileTitle = TypeStyle(size: 26, weight: .medium, tracking: -0.9)
    static let sectionHeading = TypeStyle(size: 20, weight: .bold, tracking: -0.6)
    static let cardTitle = TypeStyle(size: 17, weight: .semibold, tracking: -0.3)
    static let eyebrow = TypeStyle(size: 11, weight: .medium, tracking: 0.9)

    /// Off-grid sizes from the contract that the 4pt-grid lint would otherwise flag.
    enum Metric {
        static let pillVertical: CGFloat = 5
        static let pillHorizontal: CGFloat = 9
    }

    /// Dark scrim over gradient tiles (web: rgba(9,9,9,.28)).
    static let scrim = background.opacity(0.28)

    /// Per-tone dark tinted bases behind a `GradientTile`.
    static let tileBaseMagenta = Color(hex: 0x2A0F33)
    static let tileBaseViolet = Color(hex: 0x1A1240)
    static let tileBaseOrange = Color(hex: 0x2E140A)

    /// Neutral dot for inactive `LiveDot`.
    static let dotIdle = Color(hex: 0x3A3A3A)

    /// Provider brand hues for Usage glyph tiles. Z.AI reuses `graphViolet`.
    static let brandClaude = Color(hex: 0xD97757)
    static let brandOpenAI = Color(hex: 0x10A37F)
    static let brandGemini = Color(hex: 0x4C7CF5)
    static let brandDeepSeek = Color(hex: 0x4D6BFE)
}

extension View {
    func themeShadow(_ style: Theme.ShadowStyle) -> some View {
        shadow(color: style.color, radius: style.radius, x: style.x, y: style.y)
    }
}

struct Hairline: View {
    var body: some View {
        Rectangle()
            .fill(Theme.border)
            .frame(height: 1)
            .accessibilityHidden(true)
    }
}

struct BannerStrip<Trailing: View>: View {
    let icon: String
    let tint: Color
    let message: String
    var lineLimit = 3
    @ViewBuilder var trailing: Trailing

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: icon)
                .font(.footnote.weight(.semibold))
                .foregroundStyle(tint)
                .frame(width: 18)
                .accessibilityHidden(true)
            Text(message)
                .font(.footnote)
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(lineLimit)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
            trailing
        }
        .padding(.leading, 12)
        .padding(.trailing, 4)
        .padding(.vertical, 2)
        .frame(minHeight: 48)
        .background(tint.opacity(0.12))
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                .stroke(tint.opacity(0.32), lineWidth: 1)
        }
        .accessibilityElement(children: .combine)
    }
}

struct DismissButton: View {
    let label: String
    let hint: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: "xmark")
                .font(.caption.weight(.bold))
                .foregroundStyle(Theme.textSecondary)
                .frame(width: 44, height: 44)
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(label)
        .accessibilityHint(hint)
    }
}

struct PressableButtonStyle: ButtonStyle {
    var scale: CGFloat = 0.96

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? scale : 1)
            .opacity(configuration.isPressed ? 0.88 : 1)
            .animation(.easeOut(duration: 0.15), value: configuration.isPressed)
    }
}
