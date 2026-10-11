import JCodeKit
import SwiftUI

/// Model + reasoning effort sheet. Surface sheet with grabber, "Model" heading and accent "Done".
/// Models sit in a bordered list; the selected row gets an accent tint and checkmark.
struct ModelEffortPickerSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var provider = "All"

    private let efforts = ["none", "low", "medium", "high", "xhigh", "max"]
    private var options: [CloudModelOption] { model.modelCatalog?.models ?? [] }
    private var providers: [String] { ["All"] + Array(Set(options.map(\.provider))).sorted() }
    private var visibleOptions: [CloudModelOption] {
        provider == "All" ? options : options.filter { $0.provider == provider }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                header
                providerPicker
                modelList
                effortPicker
                Text("Applies to the next turn in this session.")
                    .font(.footnote)
                    .foregroundStyle(Theme.textTertiary)
            }
            .padding(.horizontal, 16)
            .padding(.top, 8)
            .padding(.bottom, 32)
        }
        .background(Theme.surface)
        .task { await model.refreshModels() }
    }

    private var header: some View {
        HStack(alignment: .center) {
            Text("Model")
                .modifier(Theme.sectionHeading)
                .foregroundStyle(Theme.textPrimary)
            Spacer()
            Button("Done") { dismiss() }
                .font(Theme.sans(17, weight: .semibold))
                .foregroundStyle(Theme.accent)
                .frame(minHeight: 44)
        }
    }

    private var providerPicker: some View {
        Menu {
            ForEach(providers, id: \.self) { item in
                Button(item) { provider = item }
            }
        } label: {
            HStack {
                Text("Provider")
                    .font(.subheadline)
                    .foregroundStyle(Theme.textPrimary)
                Spacer()
                Text(provider)
                    .font(.subheadline)
                    .foregroundStyle(Theme.accent)
                Image(systemName: "chevron.down")
                    .font(Theme.icon(11, weight: .bold))
                    .foregroundStyle(Theme.textTertiary)
            }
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

    private var modelList: some View {
        VStack(spacing: 0) {
            ForEach(Array(visibleOptions.enumerated()), id: \.element.id) { index, option in
                modelRow(option)
                if index < visibleOptions.count - 1 {
                    Rectangle()
                        .fill(Theme.border)
                        .frame(height: 1)
                }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                .stroke(Theme.border, lineWidth: 1)
        }
    }

    private func modelRow(_ option: CloudModelOption) -> some View {
        let selected = option.id == model.modelCatalog?.selectedModel
        let title = ModelDisplayName.short(option.id)
        return Button {
            model.setModel(option.id)
            dismiss()
        } label: {
            HStack(spacing: 10) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(title)
                        .font(.subheadline)
                        .foregroundStyle(Theme.textPrimary)
                    Text(option.id)
                        .font(Theme.mono(11))
                        .foregroundStyle(Theme.textSecondary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                }
                Spacer(minLength: 4)
                if let context = option.contextWindow, context >= 1_000_000 {
                    Text("1M")
                        .font(Theme.mono(10))
                        .foregroundStyle(Theme.textSecondary)
                        .padding(.horizontal, 4)
                        .padding(.vertical, 2)
                        .overlay {
                            RoundedRectangle(cornerRadius: Theme.Radius.small, style: .continuous)
                                .stroke(Theme.border, lineWidth: 1)
                        }
                }
                if selected {
                    Image(systemName: "checkmark")
                        .font(Theme.icon(13, weight: .semibold))
                        .foregroundStyle(Theme.accent)
                        .accessibilityHidden(true)
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 12)
            .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
            .background(selected ? Theme.accentTint : Theme.surface)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(title)
        .accessibilityValue(selected ? "Selected" : "")
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

    private var effortPicker: some View {
        VStack(alignment: .leading, spacing: 8) {
            Eyebrow("Reasoning effort")
            HStack(spacing: 2) {
                ForEach(model.modelCatalog?.efforts ?? efforts, id: \.self) { effort in
                    let selected = model.session.reasoningEffort == effort
                    Button {
                        model.setReasoningEffort(effort)
                    } label: {
                        Text(effort)
                            .font(Theme.sans(13))
                            .lineLimit(1)
                            .minimumScaleFactor(0.7)
                            .foregroundStyle(selected ? Theme.textPrimary : Theme.textSecondary)
                            .frame(maxWidth: .infinity)
                            .frame(minHeight: 36)
                            .background(
                                selected ? Theme.border : Color.clear,
                                in: RoundedRectangle(cornerRadius: 8, style: .continuous)
                            )
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(selected ? .isSelected : [])
                }
            }
            .padding(4)
            .background(
                Theme.surfaceElevated,
                in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
            )
        }
    }
}
