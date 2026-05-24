{
  inputs = {
    flake-parts.url = "github:hercules-ci/flake-parts";
    nix-filter.url = "github:numtide/nix-filter";
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    treefmt-nix.url = "github:numtide/treefmt-nix";

    treefmt-nix.inputs.nixpkgs.follows = "nixpkgs";
  };

  outputs =
    inputs@{ flake-parts, ... }:
    flake-parts.lib.mkFlake { inherit inputs; } {
      imports = [ inputs.treefmt-nix.flakeModule ];
      systems = [ "x86_64-linux" ];
      perSystem =
        {
          pkgs,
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
            notesearch = notesearch;
            default = notesearch;
          };
        };
    };
}
