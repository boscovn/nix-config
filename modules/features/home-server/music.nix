# The music library (mpd.nix's music directory, also read by Jellyfin), owned
# by beets: `music-import [BEET OPTS...] [PATH...]` splits CUE + single-file
# images into tracks (cue-split.py, Jellyfin needs one file per track) and
# imports into beets (defaulting to soulseek/downloads when no paths are given;
# staging CUE splits and using --copy for paths under torrents or with -c/-M).
#
# The library lives in ~/mediamanager/data, shared with that Docker stack
# through the `media` group: setgid dirs and group-writable files, every
# writer running with umask 002. So do beets, cue-split and music-import;
# radxa's shell umask (022) would leave new files without group write. Files
# beets downloads (fetchart's covers) are created private (600) whatever the
# umask, so after every beet command a hook puts stragglers back on the group.
{
  homeManager.homeServer =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      library = config.services.mpd.musicDirectory;
      dataDir = dirOf library;

      fix-perms = pkgs.writeShellApplication {
        name = "music-fix-perms";
        runtimeInputs = [
          pkgs.coreutils
          pkgs.findutils
        ];
        text = ''
          library=${lib.escapeShellArg library}
          find "$library" ! -group media -exec chgrp media {} +
          find "$library" -type f ! -perm -664 -exec chmod g+rw,o+r {} +
          find "$library" -type d ! -perm -2775 -exec chmod g+rwxs,o+rx {} +
        '';
      };

      cue-split = pkgs.writeShellApplication {
        name = "cue-split";
        runtimeInputs = [
          pkgs.unflac
          pkgs.ffmpeg
        ];
        text = ''
          exec ${pkgs.python3}/bin/python3 ${./cue-split.py} \
            --originals ${lib.escapeShellArg "${dataDir}/cue-originals"} "$@"
        '';
      };

      music-import = pkgs.writeShellApplication {
        name = "music-import";
        runtimeInputs = [
          cue-split
          config.programs.beets.package
        ];
        text = ''
          exec ${pkgs.python3}/bin/python3 ${./music-import.py} \
            --default-dir ${lib.escapeShellArg "${dataDir}/soulseek/downloads"} \
            --torrents-dir ${lib.escapeShellArg "${dataDir}/torrents"} \
            --stage-parent ${lib.escapeShellArg dataDir} \
            -- "$@"
        '';
      };
    in
    {
      programs.beets = {
        enable = true;
        package = pkgs.symlinkJoin {
          name = "beets-umask-${pkgs.beets.version}";
          paths = [ pkgs.beets ];
          nativeBuildInputs = [ pkgs.makeWrapper ];
          postBuild = ''
            wrapProgram $out/bin/beet --run 'umask 002'
          '';
        };
        settings = {
          directory = library;
          original_date = true;
          per_disc_numbering = true;
          import = {
            move = true;
            write = true;
            # Next to the library database (beets doesn't create the log's directory).
            log = "${config.xdg.configHome}/beets/import.log";
          };
          paths = {
            default = "$albumartist/($year) $album%aunique{}/%if{$multidisc,Disc $disc/}$track $title";
            comp = "Compilations/($year) $album%aunique{}/%if{$multidisc,Disc $disc/}$track $title";
            singleton = "$artist/Singles/$title";
          };
          item_fields = {
            multidisc = "1 if disctotal > 1 or disc > 1 else 0";
          };
          # The MusicBrainz autotagger is a plugin, only on by default when
          # no plugins are listed.
          plugins = [
            "musicbrainz"
            "chroma"
            "fromfilename"
            "inline"
            "fetchart"
            "embedart"
            "hook"
          ];
          hook.hooks = [
            {
              event = "cli_exit";
              command = lib.getExe fix-perms;
            }
          ];
        };
        # mpd rescans after imports.
        mpdIntegration.enableUpdate = true;
      };

      home.packages = [
        cue-split
        music-import
      ];
    };
}
