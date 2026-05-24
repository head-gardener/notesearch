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

          checks.default = pkgs.runCommand "notesearch-e2e"
            {
              nativeBuildInputs = [
                notesearch
                pkgs.ripgrep
                (pkgs.python3.withPackages (ps: [ ps.pyyaml ps.llama-cpp-python ]))
              ];
              src = ./testdata;
              vecExt = "${pkgs.sqlite-vec}/lib/vec0.so";
              sitePackages = "${notesearch}/${pkgs.python3.sitePackages}";
            }
            ''
              export HOME="$TMPDIR"
              export XDG_CACHE_HOME="$TMPDIR/.cache"

              mkdir -p "$TMPDIR/notes"
              cp -r "$src"/* "$TMPDIR/notes/"

              cat > "$TMPDIR/config.yaml" <<YAML
              notes_dir: $TMPDIR/notes
              db:
                sqlite_vec_path: $TMPDIR/notesearch.sqlite
                sqlite_vec_extension_path: $vecExt
              embedding:
                model_path: ""
              search:
                editor: echo
              YAML

              # --- test: help ---
              notesearch --help > /dev/null && echo "PASS: --help" || { echo "FAIL: --help"; exit 1; }
              notesearch ingest --help > /dev/null && echo "PASS: ingest --help" || { echo "FAIL: ingest --help"; exit 1; }
              notesearch search --help > /dev/null && echo "PASS: search --help" || { echo "FAIL: search --help"; exit 1; }
              notesearch config --help > /dev/null && echo "PASS: config --help" || { echo "FAIL: config --help"; exit 1; }

              # --- test: config output ---
              notesearch --config "$TMPDIR/config.yaml" config > "$TMPDIR/config_out.yaml"
              grep -q "notes_dir:" "$TMPDIR/config_out.yaml" && echo "PASS: config output" || { echo "FAIL: config output"; exit 1; }

              # --- test: ingest ---
              notesearch --config "$TMPDIR/config.yaml" ingest > /dev/null 2>&1
              python3 <<'PYEOF'
              import sqlite3, os
              db_path = os.environ["TMPDIR"] + "/notesearch.sqlite"
              vec_ext = os.environ["vecExt"]
              conn = sqlite3.connect(db_path)
              conn.enable_load_extension(True)
              conn.load_extension(vec_ext)
              conn.enable_load_extension(False)
              n = conn.execute("SELECT COUNT(*) FROM note_chunks").fetchone()[0]
              conn.close()
              assert n >= 5, f"expected >=5 chunks, got {n}"
              print(f"PASS: {n} chunks ingested")
              PYEOF

              # --- test: fuzzy search via internal API ---
              python3 <<'PYEOF'
              import sys, os
              sys.path.insert(0, os.environ["sitePackages"])
              from notesearch import search as s
              from pathlib import Path
              notes_dir = Path(os.environ["TMPDIR"]) / "notes"
              globs = ["*.md", "*.norg"]

              for q, expected in [("goroutines", 1), ("carbonara", 1), ("nix flake", 0)]:
                  results = s._fuzzy_search(q, notes_dir, globs)
                  assert len(results) >= expected, f"query '{q}': expected >={expected}, got {len(results)}"
                  print(f"PASS: fuzzy '{q}' -> {len(results)} results")

              nonsense = s._fuzzy_search("xyznonexistent12345", notes_dir, globs)
              assert len(nonsense) == 0, "nonsense query should return empty"
              print("PASS: nonsense query returns empty")
              PYEOF

              touch "$out"
            '';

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
