import SwiftUI

/// Index row for one Brain page: title (15pt), mono path or snippet (10pt), compact age and chevron.
/// Rows sit inside one shared container and are separated by `borderSoft`. Min height 44.
struct BrainPageRow: View {
    let title: String
    let detail: String
    let tags: [String]
    var mtime: Int? = nil
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(alignment: .center, spacing: 12) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(title)
                        .font(Theme.sans(15))
                        .foregroundStyle(Theme.textPrimary)
                        .lineLimit(1)
                    Text(detail)
                        .font(Theme.mono(10))
                        .foregroundStyle(Theme.textTertiary)
                        .lineLimit(2)
                    if !tags.isEmpty {
                        Text(tags.prefix(4).map { "#\($0)" }.joined(separator: "  "))
                            .font(Theme.mono(10))
                            .foregroundStyle(Theme.textTertiary)
                            .lineLimit(1)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                if let age = BrainTime.compactAge(mtime) {
                    Text(age)
                        .font(Theme.sans(11))
                        .foregroundStyle(Theme.textTertiary)
                        .monospacedDigit()
                }
                Image(systemName: "chevron.right")
                    .font(Theme.icon(12, weight: .semibold))
                    .foregroundStyle(Theme.textTertiary)
                    .accessibilityHidden(true)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 14)
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .contentShape(Rectangle())
            .overlay(alignment: .bottom) {
                Rectangle().fill(Theme.borderSoft).frame(height: 1).accessibilityHidden(true)
            }
        }
        .buttonStyle(.plain)
    }
}

/// Folder header inside the Brain index: 13pt semibold name plus a mono count capsule. Min height 44.
struct BrainFolderLabel: View {
    let path: String
    let count: Int

    var body: some View {
        HStack(spacing: 8) {
            Text(path)
                .font(Theme.sans(13, weight: .semibold))
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
            Spacer(minLength: 8)
            Text("\(count)")
                .font(Theme.mono(10, weight: .medium))
                .monospacedDigit()
                .foregroundStyle(Theme.textTertiary)
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(Theme.surfaceElevated, in: Capsule())
        }
        .padding(.horizontal, 16)
        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
        .contentShape(Rectangle())
        .overlay(alignment: .bottom) {
            Rectangle().fill(Theme.borderSoft).frame(height: 1).accessibilityHidden(true)
        }
    }
}

/// Time helpers shared by the Brain index and reader. `mtime` is Unix seconds from the API.
enum BrainTime {
    /// Compact age such as "2d" or "3w". Nil when the page has no timestamp.
    static func compactAge(_ mtime: Int?, now: Date = .now) -> String? {
        guard let mtime, mtime > 0 else { return nil }
        let seconds = max(0, now.timeIntervalSince1970 - TimeInterval(mtime))
        let minute = 60.0, hour = 3600.0, day = 86_400.0
        switch seconds {
        case ..<hour: return "\(max(1, Int(seconds / minute)))m"
        case ..<day: return "\(Int(seconds / hour))h"
        case ..<(7 * day): return "\(Int(seconds / day))d"
        case ..<(30 * day): return "\(Int(seconds / (7 * day)))w"
        default: return "\(Int(seconds / (30 * day)))mo"
        }
    }

    private static let editedFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "America/Toronto")
        formatter.dateFormat = "MMM d, h:mm a"
        return formatter
    }()

    /// Absolute edited stamp in EDT, e.g. "Oct 9, 4:12 PM". Nil when unknown.
    static func editedStamp(_ mtime: Int) -> String? {
        guard mtime > 0 else { return nil }
        return editedFormatter.string(from: Date(timeIntervalSince1970: TimeInterval(mtime)))
    }
}
