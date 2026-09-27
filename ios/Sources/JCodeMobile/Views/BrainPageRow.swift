import SwiftUI

struct BrainPageRow: View {
    let title: String
    let detail: String
    let tags: [String]
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            VStack(alignment: .leading, spacing: 6) {
                Text(title)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(1)
                Text(detail)
                    .font(.caption)
                    .foregroundStyle(Theme.textTertiary)
                    .lineLimit(2)
                if !tags.isEmpty {
                    HStack(spacing: 5) {
                        ForEach(tags.prefix(4), id: \.self) { tag in
                            Text("#\(tag)")
                                .font(Theme.mono(9))
                                .foregroundStyle(Theme.cyan)
                                .padding(.horizontal, 8)
                                .padding(.vertical, 4)
                                .background(Theme.cyan.opacity(0.1))
                                .clipShape(Capsule())
                        }
                    }
                }
            }
            .padding(.vertical, 4)
            .contentShape(Rectangle())
        }
        .listRowBackground(Theme.surface)
        .buttonStyle(.plain)
    }
}
