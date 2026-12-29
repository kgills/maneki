// How values, ages and states are written on screen.

import Foundation
import SwiftUI

enum Format {
    /// "45 s ago", "3 min ago", "2 h ago", "4 days ago".
    static func age(seconds: Int?) -> String {
        guard let seconds else { return "never heard" }
        switch seconds {
        case ..<60: return "\(seconds) s ago"
        case ..<3600: return "\(seconds / 60) min ago"
        case ..<(48 * 3600): return "\(seconds / 3600) h ago"
        default: return "\(seconds / 86400) days ago"
        }
    }

    static func age(since text: String?, now: Date = Date()) -> String? {
        guard let date = APIDate.parse(text) else { return nil }
        return age(seconds: max(0, Int(now.timeIntervalSince(date))))
    }

    static func dateTime(_ text: String?) -> String? {
        guard let date = APIDate.parse(text) else { return nil }
        return date.formatted(date: .abbreviated, time: .shortened)
    }

    /// Report values in a fixed order, with names and units.
    static let valueOrder = [
        "temperature_c", "humidity_pct", "voltage_v", "battery_pct",
        "battery_low", "opening", "moisture", "moving",
    ]

    static func valueName(_ key: String) -> String {
        switch key {
        case "temperature_c": return "Temperature"
        case "humidity_pct": return "Humidity"
        case "voltage_v": return "Supply"
        case "battery_pct": return "Battery"
        case "battery_low": return "Battery low"
        case "opening": return "Open"
        case "moisture": return "Moisture"
        case "moving": return "Moving"
        default: return key.replacingOccurrences(of: "_", with: " ").capitalized
        }
    }

    /// A backup's result from systemd ("success", "exit-code", ...) in words,
    /// and whether it succeeded.
    static func backupResult(_ result: String?) -> (text: String, ok: Bool?) {
        switch result {
        case nil: return ("–", nil)
        case "success": return ("Succeeded", true)
        case "exit-code": return ("Failed", false)
        case "timeout": return ("Timed out", false)
        case "signal", "core-dump": return ("Crashed", false)
        case "oom-kill": return ("Out of memory", false)
        case let other?: return ("Failed (\(other))", false)
        }
    }

    /// "15–27 °C", "above 27 °C", "below 15 °C", or nil for no limits.
    static func limits(min: Double?, max: Double?) -> String? {
        func deg(_ d: Double) -> String {
            d == d.rounded() ? String(format: "%.0f", d) : String(format: "%.1f", d)
        }
        switch (min, max) {
        case let (min?, max?): return "\(deg(min))–\(deg(max)) °C"
        case let (nil, max?): return "above \(deg(max)) °C"
        case let (min?, nil): return "below \(deg(min)) °C"
        default: return nil
        }
    }

    static func value(_ key: String, _ value: ReportValue) -> String {
        switch value {
        case .text(let text): return text
        case .bool(let flag): return flag ? "Yes" : "No"
        case .number(let number):
            switch key {
            case "temperature_c": return String(format: "%.1f °C", number)
            case "humidity_pct": return String(format: "%.0f %%", number)
            case "voltage_v": return String(format: "%.2f V", number)
            case "battery_pct": return String(format: "%.0f %%", number)
            case "battery_low", "opening", "moisture", "moving":
                return number != 0 ? "Yes" : "No"
            default:
                return number == number.rounded() ? String(Int(number)) : String(number)
            }
        }
    }

    static func sortedValues(_ values: [String: ReportValue]) -> [(String, ReportValue)] {
        values.sorted { a, b in
            let ia = valueOrder.firstIndex(of: a.key) ?? Int.max
            let ib = valueOrder.firstIndex(of: b.key) ?? Int.max
            return ia == ib ? a.key < b.key : ia < ib
        }
    }

    static func signal(_ rssi: Int?) -> String {
        guard let rssi else { return "–" }
        return "\(rssi) dBm"
    }

    /// Bars for a signal strength, as an SF Symbol variable value.
    static func signalLevel(_ rssi: Int?) -> Double {
        guard let rssi else { return 0 }
        switch rssi {
        case (-70)...: return 1
        case (-80)...: return 0.66
        case (-90)...: return 0.33
        default: return 0.1
        }
    }

    static func rolloutState(_ state: String) -> (String, String, Color) {
        switch state {
        case "waiting": return ("Waiting", "clock", .secondary)
        case "working": return ("Updating", "arrow.triangle.2.circlepath", .blue)
        case "updated": return ("Updated", "checkmark.circle.fill", .green)
        case "already": return ("Already running it", "checkmark.circle", .green)
        case "skipped": return ("Skipped", "minus.circle", .secondary)
        case "failed": return ("Failed", "xmark.octagon.fill", .red)
        case "requested": return ("Requested", "paperplane", .blue)
        case "running": return ("Running", "arrow.triangle.2.circlepath", .blue)
        case "done": return ("Done", "checkmark.seal.fill", .green)
        case "interrupted": return ("Interrupted", "exclamationmark.triangle.fill", .orange)
        default: return (state.capitalized, "questionmark.circle", .secondary)
        }
    }
}
