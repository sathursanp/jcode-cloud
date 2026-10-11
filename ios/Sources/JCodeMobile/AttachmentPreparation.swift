import Foundation
import ImageIO
import UIKit
import UniformTypeIdentifiers

/// Mirrors web/src/components/chat/attachments.ts `attachmentLimitError`, messages verbatim.
enum AttachmentLimits {
    static let heldSendMessage = "Message held. Retry failed uploads or remove those files before sending. Your draft and attachments are preserved."

    private static let mib = 1024 * 1024

    static func error(for files: [(size: Int, mimeType: String)]) -> String? {
        if files.count > 10 { return "A message can contain at most 10 files." }
        if files.contains(where: { $0.size > 25 * mib }) { return "Each file must be at most 25 MiB." }
        if files.reduce(0, { $0 + $1.size }) > 100 * mib { return "Files must total no more than 100 MiB per message." }
        let images = files.filter { $0.mimeType.lowercased().hasPrefix("image/") }
        if images.contains(where: { $0.size > 4 * mib }) { return "Each image must be at most 4 MiB." }
        if images.count > 8 { return "A message can contain at most 8 images." }
        if images.reduce(0, { $0 + $1.size }) > 12 * mib { return "Images must total no more than 12 MiB per message." }
        return nil
    }
}

/// Downscales and re-encodes images to JPEG so each one fits the 4 MiB image limit.
enum AttachmentImagePreparer {
    enum Result {
        case ready(data: Data, thumbnail: UIImage?)
        case unreadable
        case tooLarge
    }

    private static let maxPixelSizes = [2048, 1600, 1024]
    private static let qualities: [CGFloat] = [0.8, 0.6, 0.4]

    static func prepare(_ source: Data) -> Result {
        guard let imageSource = CGImageSourceCreateWithData(source as CFData, nil) else { return .unreadable }
        for maxPixelSize in maxPixelSizes {
            guard let image = downscaled(imageSource, maxPixelSize: maxPixelSize) else { continue }
            for quality in qualities {
                if let jpeg = encodeJPEG(image, quality: quality), jpeg.count <= 4 * 1024 * 1024 {
                    return .ready(data: jpeg, thumbnail: thumbnail(imageSource))
                }
            }
        }
        return .tooLarge
    }

    private static func downscaled(_ source: CGImageSource, maxPixelSize: Int) -> CGImage? {
        CGImageSourceCreateThumbnailAtIndex(source, 0, [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: maxPixelSize,
        ] as CFDictionary)
    }

    private static func thumbnail(_ source: CGImageSource) -> UIImage? {
        downscaled(source, maxPixelSize: 112).map { UIImage(cgImage: $0) }
    }

    private static func encodeJPEG(_ image: CGImage, quality: CGFloat) -> Data? {
        let output = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(output, UTType.jpeg.identifier as CFString, 1, nil) else {
            return nil
        }
        CGImageDestinationAddImage(destination, image, [kCGImageDestinationLossyCompressionQuality: quality] as CFDictionary)
        guard CGImageDestinationFinalize(destination) else { return nil }
        return output as Data
    }
}
