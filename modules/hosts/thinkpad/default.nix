# ThinkPad: Intel UHD 620 + Nvidia MX150 (PRIME offload).
{ inputs, ... }:
let
  name = baseNameOf ./.;
in
{
  hosts.${name} = { };

  nixos.${name} =
    { config, ... }:
    {
      # Hardware from the nixos-facter report; disks from disko.
      imports = [
        inputs.disko.nixosModules.disko
        ./_disko.nix
      ];
      hardware.facter.reportPath = ./facter.json;
      sops.defaultSopsFile = ./secrets.yaml;
      # Facter would load the detected GPU drivers (i915, nvidia) in the initrd
      # (early KMS); kept out as before.
      hardware.facter.detected.boot.graphics.kernelModules = [ ];
      # Facter would set useDHCP on every detected interface, starting dhcpcd
      # alongside the existing network setup.
      hardware.facter.detected.dhcp.enable = false;

      system.stateVersion = "24.05";

      # Pascal (MX150) support ended with the 580 driver branch. The PRIME bus
      # IDs come from facter.json (nvidia-prime).
      hardware.nvidia.package = config.boot.kernelPackages.nvidiaPackages.legacy_580;
    };

  homeManager.${name} = {
    home.stateVersion = "24.05";

    programs.mpv.config = {
      # Decode on the Intel iGPU: the MX150 exposes no usable NVDEC (ffmpeg
      # -hwaccel cuda: "Hardware is lacking required capabilities" for H.264,
      # HEVC and VP9), and the iGPU avoids waking the dGPU.
      hwdec = "vaapi";
      gpu-api = "opengl";
    };
  };
}
