import SwiftUI

/// Pending attachments inside the composer card. Shown only when at least one exists.
struct ComposerAttachmentStrip: View {
    let attachments: [DraftAttachment]
    let onRemove: (UUID) -> Void
    let onRetry: (UUID) -> Void

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(attachments) { attachment in
                    ComposerAttachmentTile(
                        attachment: attachment,
                        onRemove: { onRemove(attachment.id) },
                        onRetry: { onRetry(attachment.id) }
                    )
                }
            }
            .padding(.horizontal, 12)
            .padding(.top, 12)
        }
    }
}

/// 56pt tile: thumbnail or document icon, filename and size. Uploading shows a spinner,
/// failure a red border with Retry. The remove button has a 44pt hit area.
struct ComposerAttachmentTile: View {
    let attachment: DraftAttachment
    let onRemove: () -> Void
    let onRetry: () -> Void

    private var failed: Bool { attachment.state == .failed }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
        HStack(spacing: 8) {
            preview
            VStack(alignment: .leading, spacing: 2) {
                Text(attachment.filename)
                    .font(Theme.sans(12, weight: .medium))
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                Text(failed ? "Upload failed" : sizeLabel)
                    .font(Theme.mono(10))
                    .foregroundStyle(failed ? Theme.error : Theme.textSecondary)
                    .lineLimit(1)
            }
            .frame(width: 96, alignment: .leading)
            .padding(.trailing, 4)
        }
        .frame(height: 56)
        .background(Theme.surface, in: shape)
        .overlay { shape.stroke(failed ? Theme.error : Theme.border, lineWidth: 1) }
        .overlay(alignment: .topTrailing) { removeButton }
        .accessibilityElement(children: .contain)
    }

    private var preview: some View {
        ZStack {
            if let thumbnail = attachment.thumbnail {
                Image(uiImage: thumbnail)
                    .resizable()
                    .scaledToFill()
                    .frame(width: 56, height: 56)
                    .clipped()
            } else {
                Image(systemName: "doc.fill")
                    .font(Theme.icon(20))
                    .foregroundStyle(Theme.textSecondary)
            }
            if attachment.state == .uploading {
                Color.black.opacity(0.45)
                ProgressView()
                    .controlSize(.small)
                    .tint(Theme.textPrimary)
            } else if failed {
                Color.black.opacity(0.55)
                Button(action: onRetry) {
                    VStack(spacing: 2) {
                        Image(systemName: "arrow.clockwise")
                            .font(Theme.icon(13, weight: .semibold))
                        Text("Retry")
                            .font(Theme.sans(10, weight: .semibold))
                    }
                    .foregroundStyle(Theme.textPrimary)
                    .frame(width: 56, height: 56)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Retry upload of \(attachment.filename)")
            }
        }
        .frame(width: 56, height: 56)
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.small, style: .continuous))
    }

    private var removeButton: some View {
        Button(action: onRemove) {
            Image(systemName: "xmark.circle.fill")
                .font(Theme.icon(18))
                .symbolRenderingMode(.palette)
                .foregroundStyle(Theme.textPrimary, Color.black.opacity(0.6))
                .frame(width: 44, height: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Remove \(attachment.filename)")
    }

    private var sizeLabel: String {
        ByteCountFormatter.string(fromByteCount: Int64(attachment.byteCount), countStyle: .file)
    }
}
