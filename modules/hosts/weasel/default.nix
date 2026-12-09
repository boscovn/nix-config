# NixOS-WSL host. Created from templates/wsl (see modules/flake/new-host.nix);
# the host is named after this directory.
{ inputs, ... }:
let
  name = baseNameOf ./.;
in
{
  hosts.${name}.system = "x86_64-linux";

  nixos.${name} =
    { config, ... }:
    {
      imports = [ inputs.nixos-wsl.nixosModules.default ];
      wsl.enable = true;
      wsl.defaultUser = config.dotfiles.user;

      # Windows boots WSL and owns its network: base's bootloader, firmware
      # updates and NetworkManager don't apply.
      boot.loader.systemd-boot.enable = false;
      boot.loader.efi.canTouchEfiVariables = false;
      services.fwupd.enable = false;
      networking.networkmanager.enable = false;

      # The NixOS release this host was installed with; never change it.
      system.stateVersion = "26.11";
    };

  homeManager.${name} = {
    home.stateVersion = "26.11";
    programs.git.settings.user.email = "jbosco@serviciosexternos.anaya.es";
  };
}
