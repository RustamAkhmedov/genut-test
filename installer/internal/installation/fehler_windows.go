//go:build windows

package installation

import "syscall"

var errNichtOrdner error = syscall.Errno(267) // ERROR_DIRECTORY
