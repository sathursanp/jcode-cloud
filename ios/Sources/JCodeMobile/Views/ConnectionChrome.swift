import JCodeKit
import SwiftUI

struct ErrorBanner: View {
    let message: String
    let dismiss: () -> Void

    var body: some View {
        BannerStrip(icon: "exclamationmark.triangle.fill", tint: Theme.error, message: message) {
            DismissButton(label: "Dismiss error", hint: "Hides this error message", action: dismiss)
        }
        .padding(.horizontal, 16)
    }
}

struct NoticeStack: View {
    let notices: [Notice]
    let onDismiss: (UUID) -> Void

    var body: some View {
        VStack(spacing: 6) {
            ForEach(notices) { notice in
                BannerStrip(icon: icon(notice), tint: tint(notice), message: notice.message) {
                    DismissButton(label: "Dismiss notice", hint: "Hides this notice") {
                        onDismiss(notice.id)
                    }
                }
                .transition(.opacity)
            }
        }
        .padding(.horizontal, 16)
    }

    private func icon(_ notice: Notice) -> String {
        switch notice.kind {
        case .info: "info.circle.fill"
        case .notification: "bell.fill"
        case .compaction: "arrow.down.right.and.arrow.up.left"
        }
    }
    private func tint(_ notice: Notice) -> Color {
        switch notice.kind {
        case .info: Theme.textSecondary
        case .notification: Theme.accent
        case .compaction: Theme.warning
        }
    }
}
