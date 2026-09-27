import JCodeKit
import SwiftUI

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
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    providerPicker
                    VStack(spacing: 8) {
                        ForEach(visibleOptions) { option in modelRow(option) }
                    }
                    effortPicker
                }
                .padding(16)
            }
            .background(Theme.background)
            .navigationTitle("Model and effort")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }.foregroundStyle(Theme.accent)
                }
            }
        }
        .preferredColorScheme(.dark)
        .task { await model.refreshModels() }
    }

    private var providerPicker: some View {
        Menu {
            ForEach(providers, id: \.self) { item in
                Button(item) { provider = item }
            }
        } label: {
            HStack {
                Text("Provider")
                Spacer()
                Text(provider).foregroundStyle(Theme.accent)
                Image(systemName: "chevron.down").font(.caption.weight(.bold))
            }
            .font(.subheadline.weight(.medium))
            .foregroundStyle(Theme.textPrimary)
            .padding(14)
            .background(Theme.surface)
            .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium))
        }
    }

    private func modelRow(_ option: CloudModelOption) -> some View {
        let selected = option.id == model.modelCatalog?.selectedModel
        return Button {
            model.setModel(option.id)
            dismiss()
        } label: {
            HStack(spacing: 10) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(option.label).font(.subheadline.weight(.medium)).foregroundStyle(Theme.textPrimary)
                    Text(option.providerLabel.isEmpty ? option.provider : option.providerLabel)
                        .font(.caption).foregroundStyle(Theme.textTertiary)
                }
                Spacer(minLength: 4)
                if let context = option.contextWindow, context >= 1_000_000 {
                    Text("1M")
                        .font(Theme.mono(10, weight: .semibold))
                        .foregroundStyle(Theme.cyan)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 4)
                        .background(Theme.cyan.opacity(0.12))
                        .clipShape(Capsule())
                }
                if selected { Image(systemName: "checkmark.circle.fill").foregroundStyle(Theme.accent) }
            }
            .padding(12)
            .background(Theme.surface)
            .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium))
            .overlay { RoundedRectangle(cornerRadius: Theme.Radius.medium).stroke(selected ? Theme.accent.opacity(0.45) : Theme.border, lineWidth: 1) }
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

    private var effortPicker: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("REASONING EFFORT")
                .font(.caption.weight(.semibold))
                .foregroundStyle(Theme.textTertiary)
                .tracking(0.8)
            HStack(spacing: 6) {
                ForEach(model.modelCatalog?.efforts ?? efforts, id: \.self) { effort in
                    Button {
                        model.setReasoningEffort(effort)
                    } label: {
                        Text(effort)
                            .font(Theme.mono(11, weight: .medium))
                            .foregroundStyle(model.session.reasoningEffort == effort ? Theme.background : Theme.textSecondary)
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 10)
                            .background(model.session.reasoningEffort == effort ? Theme.accent : Theme.surface)
                            .clipShape(Capsule())
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .padding(.top, 8)
    }
}
