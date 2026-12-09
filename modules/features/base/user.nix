{ config, ... }:
let
  inherit (config.my) fullName;
in
{
  nixos.base =
    { config, pkgs, ... }:
    {
      programs.zsh.enable = true;
      users.users.${config.dotfiles.user} = {
        isNormalUser = true;
        description = fullName;
        extraGroups = [
          "adbusers"
          "networkmanager"
          "video"
          "wheel"
        ];
        shell = pkgs.zsh;
      };
    };

  # Nix-on-Droid has one user, named after the host's (hosts.nix).
  nixOnDroid.base =
    { pkgs, ... }:
    {
      user.shell = "${pkgs.zsh}/bin/zsh";
    };
}
