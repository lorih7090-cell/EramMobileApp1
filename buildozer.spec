[app]

title = Eram Download Manager
package.name = eramdownloader
package.domain = org.eramsoftware

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json,html

version = 1.0.0
requirements = python3,kivy,yt-dlp,urllib3,certifi,idna,charset-normalizer

orientation = portrait
fullscreen = 0

android.permissions = INTERNET,ACCESS_NETWORK_STATE,READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE
android.api = 33
android.minapi = 24
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1
