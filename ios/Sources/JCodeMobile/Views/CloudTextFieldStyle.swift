import SwiftUI

struct CloudTextFieldStyle: ViewModifier {
    func body(content: Content) -> some View {
        content
            .font(Theme.mono(16))
            .foregroundStyle(Theme.textPrimary)
            .tint(Theme.accent)
            .padding(12)
            .background(Theme.surfaceElevated)
            .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.small))
            .overlay {
                RoundedRectangle(cornerRadius: Theme.Radius.small)
                    .stroke(Theme.border, lineWidth: 1)
            }
    }
}
