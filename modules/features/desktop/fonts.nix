{
  nixos.gui =
    { pkgs, ... }:
    {
      fonts.packages = with pkgs; [
        corefonts
        font-awesome
        liberation_ttf
        nerd-fonts.fira-code
        vista-fonts
      ];
    };
}
