# Browsers: Brave (with extensions), Chrome, and Firefox, plus the native
# messaging host for Gopass Bridge. (Home Manager cannot set extensions for
# google-chrome on Linux: Chrome only loads them from system directories.)
{
  homeManager.gui =
    { pkgs, ... }:
    let
      # gopass-jsonapi ships the manifests (and its wrapper script) itself
      nativeMessagingHosts = [ pkgs.gopass-jsonapi ];
    in
    {
      home.packages = [ pkgs.firefox ];
      programs.google-chrome = {
        enable = true;
        inherit nativeMessagingHosts;
      };
      programs.brave = {
        enable = true;
        extensions = [
          { id = "cjpalhdlnbpafiamejdnhcphjbkeiagm"; } # uBlock Origin
          { id = "kkhfnlkhiapbiehimabddjbimfaijdhk"; } # Gopass Bridge
          { id = "hfjbmagddngcpeloejdejnfgbamkjaeg"; } # vimium
        ];
        inherit nativeMessagingHosts;
      };
    };
}
