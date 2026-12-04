package main

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
)

func TestHealthcheckReportsCertificateReadFailureBeforeDial(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.HTTPSEnabled = true
	cfg.HTTPSCertFile = filepath.Join(t.TempDir(), "missing.pem")
	err := probeHealthEndpointWithCertificate(cfg, false, nil)
	if !errors.Is(err, os.ErrNotExist) || !strings.Contains(err.Error(), "read HTTPS certificate") {
		t.Fatalf("probe = %v, want a missing certificate error", err)
	}
}

func TestHealthcheckRejectsMalformedCertificateWithoutDialing(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.HTTPSEnabled = true
	if err := probeHealthEndpointWithCertificate(cfg, false, []byte("invalid certificate")); err == nil || err.Error() != "invalid HTTPS certificate" {
		t.Fatalf("probe = %v, want an invalid HTTPS certificate error", err)
	}
}

func TestHealthcheckRejectsInvalidBasePathBeforeAccessingCertificate(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.HTTPSEnabled = true
	cfg.HTTPSCertFile = filepath.Join(t.TempDir(), "missing.pem")
	cfg.BasePathname = "/mail?filter=all"
	if err := probeHealthEndpointWithCertificate(cfg, true, nil); err == nil || errors.Is(err, os.ErrNotExist) {
		t.Fatalf("probe = %v, want invalid base path before certificate access", err)
	}
}
