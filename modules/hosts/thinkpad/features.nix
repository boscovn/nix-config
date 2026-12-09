# What this host runs: importing a feature enables it.
{ config, ... }:
let
  name = baseNameOf ./.;
  slots = config;
in
{
  nixos.${name}.imports = with slots.nixos; [
    base
    gui
    nvidia
    nvidia-prime
    cuda
    intel-graphics
    laptop
    bluetooth
    ddc
    docker
    gaming
    kdeconnect
    ssh
    secrets
    nixbuild
    tailscale
    # howdy  # paused: face match kept returning "no match"
  ];

  homeManager.${name}.imports = with slots.homeManager; [
    base
    gui
    email
    ddc
    kdeconnect
    laptop
    tailscale
    secrets
  ];
}
