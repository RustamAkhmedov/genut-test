//go:build !windows

package installation

import "syscall"

var errNichtOrdner error = syscall.ENOTDIR
