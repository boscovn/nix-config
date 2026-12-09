{
  nixos.base =
    { lib, ... }:
    {
      boot.loader.systemd-boot.enable = lib.mkDefault true;
      boot.loader.efi.canTouchEfiVariables = lib.mkDefault true;
      services.fwupd.enable = lib.mkDefault true;
    };
}
