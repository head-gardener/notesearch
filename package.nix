{
  lib,
  python3,
  fzf,
  ripgrep,
  sqlite-vec,
  makeWrapper,
}:

let
  python = python3;
in
python.pkgs.buildPythonApplication {
  pname = "notesearch";
  version = "0.1.0";
  format = "other";

  src = lib.fileset.toSource {
    root = ./.;
    fileset = ./src;
  };

  dependencies = with python.pkgs; [
    pyyaml
    llama-cpp-python
  ];

  nativeBuildInputs = [ makeWrapper ];

  buildInputs = [ fzf ripgrep sqlite-vec ];

  installPhase = ''
    runHook preInstall

    site_packages="$out/${python.sitePackages}"
    mkdir -p "$site_packages/notesearch"
    cp -r src/notesearch/*.py "$site_packages/notesearch/"

    mkdir -p "$out/bin"
    makeWrapper "${python.interpreter}" "$out/bin/notesearch" \
      --prefix PYTHONPATH : "$site_packages" \
      --prefix PYTHONPATH : "$PYTHONPATH" \
      --add-flags "-m notesearch" \
      --prefix PATH : ${lib.makeBinPath [ fzf ripgrep ]} \
      --set NOTESEARCH_DB_SQLITE_VEC_EXTENSION_PATH "${sqlite-vec}/lib/vec0.so"

    runHook postInstall
  '';

  meta.mainProgram = "notesearch";
}
