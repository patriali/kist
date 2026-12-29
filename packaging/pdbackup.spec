Name:           pdbackup
Version:        0.1.0
Release:        1
Summary:        Encrypted Linux backups to Proton Drive
# No licence has been chosen yet; do not distribute this package.
License:        LicenseRef-unspecified
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  make
BuildRequires:  python3 >= 3.9
Requires:       python3 >= 3.9
Recommends:     restic >= 0.17.1

%description
Uses restic for encrypted, deduplicated snapshots and Proton's proton-drive
program, which must be installed separately, for the upload.

%prep
%autosetup

%build
make all

%install
make install DESTDIR=%{buildroot} PREFIX=%{_prefix}

%files
%{_bindir}/pdbackup
%{_mandir}/man1/pdbackup.1*
%{_datadir}/bash-completion/completions/pdbackup
%{_datadir}/zsh/site-functions/_pdbackup
%{_datadir}/fish/vendor_completions.d/pdbackup.fish
%{_datadir}/doc/pdbackup
