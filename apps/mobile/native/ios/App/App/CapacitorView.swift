import Capacitor
import SwiftUI

/// The SwiftUI view Capacitor 9's template hosts the bridge in — overlaid so it hosts OURS.
///
/// The template builds a plain `CAPBridgeViewController`; this shell needs `MainViewController`,
/// which points the WebView at the stored server, registers the shell's plugin and routes the deep
/// links a sign-in comes back with. Until Capacitor 9 the scene's storyboard named that class; the
/// SwiftUI lifecycle has no storyboard, so the choice is made here. `App.swift` stays the
/// template's: it hands every opened URL to `SceneDelegateProxy`, which still posts the
/// `.capacitorOpenURL` notification `MainViewController` observes.
public struct CapacitorView: UIViewControllerRepresentable {
    public func makeUIViewController(context: Context) -> CAPBridgeViewController {
        MainViewController()
    }

    public func updateUIViewController(_ vc: CAPBridgeViewController, context: Context) {}
}
