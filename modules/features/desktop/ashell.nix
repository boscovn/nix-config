{
  homeManager.gui =
    { config, ... }:
    {
      # stylix's ashell target still writes the pre-0.12 schema
      # (`secondary_color`, `appearance.menu.opacity`), which ashell ignores
      # with a warning; the appearance is set below from stylix's palette.
      stylix.targets.ashell.colors.enable = false;
      stylix.targets.ashell.opacity.enable = false;

      programs.ashell.enable = true;
      programs.ashell.systemd.enable = true;
      programs.ashell.settings = {
        osd = {
          enabled = true;
          show_volume_percentage = true;
          show_brightness_percentage = true;
        };
        settings = {
          # Preserves the old `wpctl set-volume -l 1.5` headroom (boost past 100%).
          max_volume = 150;
        };
        appearance = with config.lib.stylix.colors.withHashtag; {
          # `secondary_color` became the background's weak/strong shades.
          background_color = {
            base = base00;
            weak = base01;
            strong = base02;
          };
          primary_color = base0D;
          success_color = base0B;
          warning_color = base0A;
          danger_color = base09;
          text_color = base05;
          workspace_colors = [
            base09
            base0D
          ];
          opacity = {
            default = config.stylix.opacity.desktop;
            menu = 0.8;
          };
        };

        modules = {
          center = [
            "WindowTitle"
          ];
          left = [
            "KeyboardLayout"
            "Workspaces"
          ];
          right = [
            "MediaPlayer"
            "SystemInfo"
            [
              "Tempo"
              "Privacy"
              "Tray"
              "Settings"
            ]
          ];
        };
        workspaces = {
          visibility_mode = "MonitorSpecific";
        };
        window_title = {
          mode = "Title";
          truncate_title_after_length = 75;
        };
        keyboard_layout = {
          labels = {
            "Spanish" = "🇪🇸";
            "English (US)" = "🇺🇸";
          };
        };
      };
    };
}
