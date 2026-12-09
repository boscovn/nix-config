{
  nixos.docker =
    { config, lib, ... }:
    {
      virtualisation.docker.enable = true;
      # Started on demand by the socket; a host can set this to true.
      virtualisation.docker.enableOnBoot = lib.mkDefault false;
      users.users.${config.dotfiles.user}.extraGroups = [ "docker" ];
    };
}
