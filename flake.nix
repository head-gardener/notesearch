{
  inputs = {
    flake-parts.url = "github:hercules-ci/flake-parts";
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs =
    inputs@{ flake-parts, self, ... }:
    flake-parts.lib.mkFlake { inherit inputs; } {
      systems = [ "x86_64-linux" ];
      flake = {
        nixosModules.default = import ./nixos-module.nix { inherit self; };
      };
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

              # --- test: binary works ---
              notesearch --help > /dev/null && echo "PASS: --help" || { echo "FAIL: --help"; exit 1; }
              notesearch mcp --help > /dev/null && echo "PASS: mcp --help" || { echo "FAIL: mcp --help"; exit 1; }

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

              # --- test: MCP protocol ---
              echo '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
                | notesearch --config "$TMPDIR/config.yaml" mcp \
                | python3 -c "import sys, json; r=json.loads(sys.stdin.readline()); assert r['result']['serverInfo']['name']=='notesearch'"
              echo "PASS: MCP initialize"

              echo '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' \
                | notesearch --config "$TMPDIR/config.yaml" mcp \
                | python3 -c "
              import sys, json
              r = json.loads(sys.stdin.readline())
              names = {t['name'] for t in r['result']['tools']}
              for t in ('search_notes', 'list_notes', 'list_files', 'read_file'):
                  assert t in names, f'missing {t}'
              print(f'PASS: {len(names)} MCP tools')
              "

              echo '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"search_notes","arguments":{"query":"goroutines"}}}' \
                | notesearch --config "$TMPDIR/config.yaml" mcp \
                | python3 -c "
              import sys, json
              r = json.loads(sys.stdin.readline())
              text = r['result']['content'][0]['text']
              assert 'programming-languages' in text, 'expected file not found'
              print(f'PASS: MCP search ({len(text)} chars)')
              "

              python3 <<'PYEOF'
              import sys, os
              sys.path.insert(0, os.environ["sitePackages"])
              from notesearch import search as s
              from pathlib import Path
              notes_dir = Path(os.environ["TMPDIR"]) / "notes"
              globs = ["*.md", "*.norg"]

              results = s._fuzzy_search("goroutines", notes_dir, globs)
              assert len(results) > 0, "no results for goroutines"
              print(f"PASS: fuzzy search ({len(results)} results)")

              empty = s._fuzzy_search("xyznonexistent12345", notes_dir, globs)
              assert len(empty) == 0, "nonsense query should return empty"
              print("PASS: empty query")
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
