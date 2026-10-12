import SwiftUI

/// Transcript images (tool screenshots, sent photos) loaded from the Cloud API; tap opens a zoomable viewer.
struct TranscriptImages: View {
    enum Style { case grid, thumbnail }

    @Environment(AppModel.self) private var model
    let paths: [String]
    var style: Style = .grid
    @State private var viewing: ViewedImage? = nil

    var body: some View {
        let urls = paths.compactMap { model.transcriptImageURL($0) }
        if !urls.isEmpty {
            Group {
                if style == .grid {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 140), spacing: 8)], spacing: 8) {
                        ForEach(urls, id: \.self, content: tile)
                    }
                } else {
                    HStack(spacing: 6) { ForEach(urls, id: \.self, content: tile) }
                }
            }
            .fullScreenCover(item: $viewing) { ZoomableImageViewer(url: $0.url) }
        }
    }

    private func tile(_ url: URL) -> some View {
        Button { viewing = ViewedImage(url: url) } label: {
            AsyncImage(url: url) { phase in
                switch phase {
                case let .success(image):
                    image.resizable().aspectRatio(contentMode: style == .grid ? .fit : .fill)
                case .failure:
                    Image(systemName: "photo").foregroundStyle(Theme.textTertiary)
                default:
                    ProgressView().tint(Theme.textTertiary)
                }
            }
            .frame(maxWidth: style == .grid ? .infinity : 96, minHeight: 72, maxHeight: style == .grid ? 140 : 72)
            .frame(width: style == .thumbnail ? 96 : nil)
            .background(Theme.surface)
            .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Theme.border, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(style == .grid ? "Tool image" : "Sent image")
        .accessibilityHint("Opens full size")
    }
}

private struct ViewedImage: Identifiable {
    let url: URL
    var id: String { url.absoluteString }
}

/// Full-screen image with pinch-to-zoom, drag to pan, and double-tap to reset.
private struct ZoomableImageViewer: View {
    let url: URL
    @Environment(\.dismiss) private var dismiss
    @State private var scale: CGFloat = 1
    @State private var lastScale: CGFloat = 1
    @State private var offset: CGSize = .zero
    @State private var lastOffset: CGSize = .zero

    var body: some View {
        ZStack(alignment: .topTrailing) {
            Theme.background.ignoresSafeArea()
            AsyncImage(url: url) { phase in
                if case let .success(image) = phase {
                    image.resizable().aspectRatio(contentMode: .fit)
                } else if case .failure = phase {
                    Label("Couldn't load image", systemImage: "photo").foregroundStyle(Theme.textSecondary)
                } else {
                    ProgressView().tint(Theme.textSecondary)
                }
            }
            .scaleEffect(scale)
            .offset(offset)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .gesture(
                MagnifyGesture()
                    .onChanged { scale = max(1, min(lastScale * $0.magnification, 6)) }
                    .onEnded { _ in lastScale = scale }
                    .simultaneously(with: DragGesture()
                        .onChanged { offset = CGSize(width: lastOffset.width + $0.translation.width, height: lastOffset.height + $0.translation.height) }
                        .onEnded { _ in lastOffset = offset })
            )
            .onTapGesture(count: 2) {
                withAnimation(.easeOut(duration: 0.2)) { scale = 1; lastScale = 1; offset = .zero; lastOffset = .zero }
            }
            Button { dismiss() } label: {
                Image(systemName: "xmark").font(Theme.icon(14, weight: .bold))
                    .frame(width: 44, height: 44)
                    .background(Circle().fill(Theme.surfaceElevated))
            }
            .foregroundStyle(Theme.textPrimary)
            .padding(16)
            .accessibilityLabel("Close image")
        }
    }
}
