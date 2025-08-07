# https://nixos.org/manual/nixpkgs/stable/#how-to-consume-python-modules-using-pip-in-a-virtual-environment-like-i-am-used-to-on-other-operating-systems
{
  inputs = {
    flake-utils.url = "github:numtide/flake-utils";
    nixpkgs-unstable.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
  };
  outputs = {self, nixpkgs-unstable, flake-utils }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = import nixpkgs-unstable { inherit system; };
      in {
        devShell = pkgs.mkShell {
          # venvDir = "./.venv";
          # Python packages may expect some libraries to be available, if so,
          # find the package that contains them, and add them to
          # $LD_LIBRARY_PATH here.
          # LD_LIBRARY_PATH = "${pkgs.zlib}/lib:${pkgs.stdenv.cc.cc.lib}/lib"
          packages = with pkgs; [
            bashInteractive
            python3
            # python3Packages.venvShellHook
            python3Packages.beautifulsoup4
            (python3Packages.ebooklib.overrideAttrs (prev: {
              src = pkgs.fetchFromGitHub {
                owner = "aerkalov";
                repo = "ebooklib";
                rev = "629753984ca4b427c373126b81e0cae4a97dc4ea";
                hash = "sha256-kab/pfLQmmXrnSKLo0VBpX5TP636gdUbElRVChBD9b0=";
              };
            }))
            python3Packages.debugpy

            # Add as many packages as possible here, the remaining ones via
            # `pip install` after nix develop.
            # python3Packages.numpy
          ];
        };
      }
    );
}
