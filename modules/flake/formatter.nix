{ inputs, self, ... }:
{
  perSystem =
    { pkgs, ... }:
    let
      treefmtEval = inputs.treefmt-nix.lib.evalModule pkgs {
        # used to find the project root
        projectRootFile = "flake.nix";
        programs = {
          nixfmt.enable = true;
          ruff-format = {
            enable = true;
            lineLength = 120;
          };
          stylua.enable = true;
          shfmt = {
            enable = true;
            indent_size = 2;
          };
        };
        settings.formatter = {
          shfmt.options = [ "-ci" ];
          stylua.options = [
            "--indent-type"
            "Spaces"
            "--indent-width"
            "2"
            "--column-width"
            "120"
          ];
        };
      };
    in
    {
      formatter = treefmtEval.config.build.wrapper;
      checks.formatting = treefmtEval.config.build.check self;
    };
}
