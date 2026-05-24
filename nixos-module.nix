{
  self
}:
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.services.notesearch;
  notesearch = cfg.package;
in
{
  options.services.notesearch = {
    enable = lib.mkEnableOption "notesearch nightly re-ingest service";

    package = lib.mkPackageOption self.packages.${pkgs.stdenv.hostPlatform.system} "notesearch" { };

    configPath = lib.mkOption {
      type = lib.types.nullOr lib.types.path;
      default = null;
      description = "Path to notesearch config file. If null, uses default XDG config location.";
    };

    environment = lib.mkOption {
      type = lib.types.attrsOf lib.types.str;
      default = { };
      description = "Extra environment variables for the service.";
    };

    extraArgs = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ ];
      description = "Extra CLI arguments passed to notesearch ingest (e.g. --full).";
    };

    timerConfig = lib.mkOption {
      type = lib.types.attrsOf lib.types.str;
      default = {
        OnCalendar = "02:00";
        Persistent = "true";
      };
      description = "systemd timer configuration. Defaults to daily at 2:00 AM.";
    };
  };

  config = lib.mkIf cfg.enable {
    systemd.user.services.notesearch-ingest = {
      description = "Re-ingest notes into notesearch database";
      environment = cfg.environment;

      serviceConfig = {
        Type = "oneshot";
        ExecStart = lib.concatStringsSep " " (
          [ (lib.getExe notesearch) ]
          ++ lib.optionals (cfg.configPath != null) [ "--config" cfg.configPath ]
          ++ [ "ingest" ]
          ++ cfg.extraArgs
        );
      };
    };

    systemd.user.timers.notesearch-ingest = {
      description = "Timer for nightly notesearch re-ingest";
      wantedBy = [ "timers.target" ];

      timerConfig = cfg.timerConfig // {
        Unit = "notesearch-ingest.service";
      };
    };
  };
}
