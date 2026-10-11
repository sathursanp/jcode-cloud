import PhotosUI
import SwiftUI
import UniformTypeIdentifiers

/// Reads picker output into bytes for `AppModel.addAttachment`. Unreadable items are skipped.
enum ComposerImport {
    struct File {
        let data: Data
        let filename: String
        let mimeType: String
    }

    static func photos(_ items: [PhotosPickerItem]) async -> [File] {
        var files: [File] = []
        for (index, item) in items.enumerated() {
            guard let data = try? await item.loadTransferable(type: Data.self) else { continue }
            let type = item.supportedContentTypes.first
            let ext = type?.preferredFilenameExtension ?? "jpg"
            let mime = type?.preferredMIMEType ?? "image/jpeg"
            files.append(File(data: data, filename: "photo-\(index + 1).\(ext)", mimeType: mime))
        }
        return files
    }

    /// Reads security-scoped file URLs off the main thread.
    static func files(_ urls: [URL]) async -> [File] {
        await Task.detached(priority: .userInitiated) {
            urls.compactMap { url -> File? in
                let scoped = url.startAccessingSecurityScopedResource()
                defer { if scoped { url.stopAccessingSecurityScopedResource() } }
                guard let data = try? Data(contentsOf: url) else { return nil }
                let mime = UTType(filenameExtension: url.pathExtension)?.preferredMIMEType
                    ?? "application/octet-stream"
                return File(data: data, filename: url.lastPathComponent, mimeType: mime)
            }
        }.value
    }
}
