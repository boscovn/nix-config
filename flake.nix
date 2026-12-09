{
  description = "NixOS configuration";

  # Inputs are tack pins (.tack/pins.toml, locked in .tack/pins.lock.json),
  # not flake inputs: `tack look`, `tack update [pin]`, `tack undo`.
  # flake-parts expects `inputs.self`, so it is added here.

  # Every .nix file under modules/ is a flake-parts module (import-tree);
  # paths containing `/_` are skipped. See AGENTS.md.
  outputs =
    { self, ... }:
    let
      inputs = import ./.tack { } // {
        inherit self;
      };
    in
    inputs.flake-parts.lib.mkFlake { inherit inputs; } {
      imports = [ (inputs.import-tree ./modules) ];
    };
}
