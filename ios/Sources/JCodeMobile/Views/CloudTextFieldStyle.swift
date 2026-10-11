import SwiftUI

/// Input field: `surfaceElevated`, 1px `border`, `Radius.medium`, 44pt minimum height,
/// `textPrimary` text, `accent` tint (cursor and selection).
struct CloudTextFieldStyle: ViewModifier {
    func body(content: Content) -> some View {
        content
            .font(Theme.mono(15))
            .foregroundStyle(Theme.textPrimary)
            .tint(Theme.accent)
            .padding(.horizontal, 12)
            .frame(minHeight: 44)
            .background(
                Theme.surfaceElevated,
                in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
            )
            .overlay {
                RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                    .stroke(Theme.border, lineWidth: 1)
            }
    }
}
