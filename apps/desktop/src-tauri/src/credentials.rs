//! Windows Credential Manager integration via `advapi32.dll` FFI.
//!
//! Stores Aura's 32-byte (256-bit) SQLCipher database encryption key under
//! `Aura/DatabaseKey/v1` (CRED_TYPE_GENERIC, CRED_PERSIST_LOCAL_MACHINE).
//! Never logs, prints, or returns the key to the WebView frontend.

use crate::backend_client::{bytes_to_hex, generate_random_bytes, zeroize_bytes};
use std::path::Path;

pub const DB_KEY_TARGET: &str = "Aura/DatabaseKey/v1";
const DB_KEY_LEN: usize = 32;

#[derive(Debug, PartialEq, Eq)]
pub enum KeyAction {
    UseExisting,
    GenerateAndStore,
}

/// Fail-closed policy deciding how to initialize the database key.
pub fn resolve_db_key_action(cred_exists: bool, db_exists: bool) -> Result<KeyAction, String> {
    match (cred_exists, db_exists) {
        (true, _) => Ok(KeyAction::UseExisting),
        (false, false) => Ok(KeyAction::GenerateAndStore),
        (false, true) => Err(
            "Database encryption key is missing from Windows Credential Manager while the encrypted \
             Aura database already exists. Refusing to generate a replacement key or open the database \
             unencrypted. Restore the Windows Credential Manager entry 'Aura/DatabaseKey/v1' or \
             move the existing database aside before creating a fresh one."
                .into(),
        ),
    }
}

pub fn validate_raw_key_len(blob_len: usize) -> Result<(), String> {
    if blob_len != DB_KEY_LEN {
        return Err(
            "Stored database encryption key in Windows Credential Manager has an invalid length."
                .into(),
        );
    }
    Ok(())
}

#[cfg(target_os = "windows")]
mod wincred {
    use super::*;
    use core::ffi::c_void;

    const CRED_TYPE_GENERIC: u32 = 1;
    const CRED_PERSIST_LOCAL_MACHINE: u32 = 2;
    const ERROR_NOT_FOUND: u32 = 1168;

    #[repr(C)]
    struct FileTime {
        dw_low_date_time: u32,
        dw_high_date_time: u32,
    }

    #[repr(C)]
    struct CredentialW {
        flags: u32,
        cred_type: u32,
        target_name: *mut u16,
        comment: *mut u16,
        last_written: FileTime,
        credential_blob_size: u32,
        credential_blob: *mut u8,
        persist: u32,
        attribute_count: u32,
        attributes: *mut c_void,
        target_alias: *mut u16,
        user_name: *mut u16,
    }

    #[link(name = "advapi32")]
    extern "system" {
        fn CredReadW(
            target_name: *const u16,
            cred_type: u32,
            flags: u32,
            credential: *mut *mut CredentialW,
        ) -> i32;
        fn CredWriteW(credential: *const CredentialW, flags: u32) -> i32;
        fn CredFree(buffer: *mut c_void);
    }

    #[link(name = "kernel32")]
    extern "system" {
        fn GetLastError() -> u32;
    }

    fn to_wide_null(s: &str) -> Vec<u16> {
        s.encode_utf16().chain(std::iter::once(0)).collect()
    }

    pub fn read_key(target: &str) -> Result<Option<[u8; DB_KEY_LEN]>, String> {
        let wide_target = to_wide_null(target);
        let mut cred_ptr: *mut CredentialW = std::ptr::null_mut();
        let ok = unsafe { CredReadW(wide_target.as_ptr(), CRED_TYPE_GENERIC, 0, &mut cred_ptr) };
        if ok == 0 {
            let err = unsafe { GetLastError() };
            if err == ERROR_NOT_FOUND {
                return Ok(None);
            }
            return Err(format!(
                "Failed to read database encryption key from Windows Credential Manager (Win32 error {err})."
            ));
        }
        if cred_ptr.is_null() {
            return Err("Windows Credential Manager returned a null credential pointer.".into());
        }

        let result = (|| -> Result<[u8; DB_KEY_LEN], String> {
            let cred = unsafe { &*cred_ptr };
            validate_raw_key_len(cred.credential_blob_size as usize)?;
            if cred.credential_blob.is_null() {
                return Err("Stored database encryption key blob is null.".into());
            }
            let slice =
                unsafe { std::slice::from_raw_parts(cred.credential_blob, DB_KEY_LEN) };
            let mut key = [0u8; DB_KEY_LEN];
            key.copy_from_slice(slice);
            Ok(key)
        })();

        unsafe { CredFree(cred_ptr.cast::<c_void>()) };
        result.map(Some)
    }

    pub fn write_key(target: &str, key: &[u8; DB_KEY_LEN]) -> Result<(), String> {
        let mut wide_target = to_wide_null(target);
        let mut wide_comment =
            to_wide_null("Aura SQLCipher AES-256 database encryption key (do not delete).");
        let mut wide_user = to_wide_null("Aura");
        let mut blob = *key;

        let cred = CredentialW {
            flags: 0,
            cred_type: CRED_TYPE_GENERIC,
            target_name: wide_target.as_mut_ptr(),
            comment: wide_comment.as_mut_ptr(),
            last_written: FileTime {
                dw_low_date_time: 0,
                dw_high_date_time: 0,
            },
            credential_blob_size: blob.len() as u32,
            credential_blob: blob.as_mut_ptr(),
            persist: CRED_PERSIST_LOCAL_MACHINE,
            attribute_count: 0,
            attributes: std::ptr::null_mut(),
            target_alias: std::ptr::null_mut(),
            user_name: wide_user.as_mut_ptr(),
        };

        let ok = unsafe { CredWriteW(&cred, 0) };
        zeroize_bytes(&mut blob);
        if ok == 0 {
            let err = unsafe { GetLastError() };
            return Err(format!(
                "Failed to store database encryption key in Windows Credential Manager (Win32 error {err})."
            ));
        }
        Ok(())
    }
}

/// Load the existing DB key from Windows Credential Manager, or create one ONLY when no DB exists.
/// Returns the 64-char lowercase hex representation; caller must zeroize it immediately after piping.
#[cfg(target_os = "windows")]
pub fn load_or_create_db_key_hex(db_path: &Path) -> Result<String, String> {
    let db_exists = db_path.exists();
    match wincred::read_key(DB_KEY_TARGET)? {
        Some(mut key) => {
            let hex = bytes_to_hex(&key);
            zeroize_bytes(&mut key);
            Ok(hex)
        }
        None => {
            resolve_db_key_action(false, db_exists)?;
            let mut key = generate_random_bytes()?;
            // Guard against overwriting if a credential appeared concurrently.
            if let Some(mut existing) = wincred::read_key(DB_KEY_TARGET)? {
                zeroize_bytes(&mut key);
                let hex = bytes_to_hex(&existing);
                zeroize_bytes(&mut existing);
                return Ok(hex);
            }
            let write_res = wincred::write_key(DB_KEY_TARGET, &key);
            if let Err(e) = write_res {
                zeroize_bytes(&mut key);
                return Err(e);
            }
            let hex = bytes_to_hex(&key);
            zeroize_bytes(&mut key);
            Ok(hex)
        }
    }
}

#[cfg(not(target_os = "windows"))]
pub fn load_or_create_db_key_hex(_db_path: &Path) -> Result<String, String> {
    Err("Windows Credential Manager is required for Aura database encryption.".into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn existing_credential_is_always_reused() {
        assert_eq!(resolve_db_key_action(true, false).unwrap(), KeyAction::UseExisting);
        assert_eq!(resolve_db_key_action(true, true).unwrap(), KeyAction::UseExisting);
    }

    #[test]
    fn missing_credential_without_db_generates_new_key() {
        assert_eq!(
            resolve_db_key_action(false, false).unwrap(),
            KeyAction::GenerateAndStore
        );
    }

    #[test]
    fn missing_credential_with_existing_db_fails_closed() {
        let err = resolve_db_key_action(false, true).unwrap_err();
        assert!(err.contains("Refusing to generate a replacement key"));
        assert!(err.contains(DB_KEY_TARGET));
    }

    #[test]
    fn key_length_validation_rejects_wrong_sizes() {
        assert!(validate_raw_key_len(32).is_ok());
        assert!(validate_raw_key_len(0).is_err());
        assert!(validate_raw_key_len(16).is_err());
        assert!(validate_raw_key_len(64).is_err());
    }
}
