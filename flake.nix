{
  inputs = {
    flake-parts.url = "github:hercules-ci/flake-parts";
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  };

  outputs =
    inputs@{ flake-parts, ... }:
    flake-parts.lib.mkFlake { inherit inputs; } {
      systems = [ "x86_64-linux" ];
      perSystem =
        {
          pkgs,
          lib,
          ...
        }:
        let
          notesearch = pkgs.callPackage ./package.nix { };
        in
        {
          devShells.default = pkgs.mkShell {
            packages = with pkgs; [
              black
              pyright
              python3
              python3Packages.llama-cpp-python
              ruff

              fzf
              lazysql
              llama-cpp
              ripgrep
              sqlite-vec
            ];

            shellHook = ''
              . .venv/bin/activate
            '';
          };

          packages = {
            notesearch-desktop = pkgs.makeDesktopItem {
              name = "notesearch";
              desktopName = "Note Search";
              comment = "Semantic and fuzzy search for personal notes";
              exec = "${lib.getExe notesearch} search";
              icon = "text-x-markdown";
              terminal = true;
              categories = [ "Utility" ];
            };

            notesearch = notesearch;
            default = notesearch;
          };
        };
    };
}
