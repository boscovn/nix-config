{ inputs, ... }:
{
  systems = [
    "x86_64-linux"
    "aarch64-linux"
  ];

  # flake-parts finds nixpkgs in the flake's own inputs (`self.inputs`), which
  # are empty: inputs are tack pins (flake.nix).
  perSystem =
    { system, ... }:
    {
      _module.args.pkgs = inputs.nixpkgs.legacyPackages.${system};
    };
}
