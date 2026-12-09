{
  nixos.base =
    { lib, ... }:
    {
      networking.networkmanager.enable = lib.mkDefault true;
      security.pki.certificates = [
        (builtins.readFile ../../../certs/pimps.crt)
        (builtins.readFile ../../../certs/pim.pa.crt)
      ];
    };
}
