#include <Arduino.h>
#include "esp_camera.h"
#include "BluetoothSerial.h"
#include "esp_bt_device.h"
#include "esp_gap_bt_api.h"

#if !defined(CONFIG_BT_ENABLED) || !defined(CONFIG_BLUEDROID_ENABLED)
#error Bluetooth is not enabled in this build.
#endif

#if !defined(CONFIG_BT_SPP_ENABLED)
#error This sketch needs Classic Bluetooth SPP. It works on original ESP32 boards, not ESP32-S3/C3 BLE-only boards.
#endif

BluetoothSerial SerialBT;

// ---------------------------
// Board-specific camera pins
// ---------------------------
#define PWDN_GPIO_NUM    32   // If camera init fails, try -1 on your exact clone
#define RESET_GPIO_NUM    5
#define XCLK_GPIO_NUM    15
#define SIOD_GPIO_NUM    22
#define SIOC_GPIO_NUM    23

#define Y9_GPIO_NUM      39
#define Y8_GPIO_NUM      34
#define Y7_GPIO_NUM      33
#define Y6_GPIO_NUM      27
#define Y5_GPIO_NUM      12
#define Y4_GPIO_NUM      35
#define Y3_GPIO_NUM      14
#define Y2_GPIO_NUM       2
#define VSYNC_GPIO_NUM   18
#define HREF_GPIO_NUM    36
#define PCLK_GPIO_NUM    26

// ---------------------------
// Bluetooth settings
// ---------------------------
static const char *BT_DEVICE_NAME = "ESP32_OV5640_CAM";
static const char *BT_PIN_CODE    = "1234";   // change later if you want
static const size_t BT_CHUNK_SIZE = 512;
static const int DEFAULT_JPEG_QUALITY = 8;    // lower = better quality, practical high-quality default

// ---------------------------
// Image protocol header
// Little-endian binary header:
// 0..3   magic = 'IMG1'
// 4..7   jpg_len (uint32_t)
// 8..9   width   (uint16_t)
// 10..11 height  (uint16_t)
// 12     format  (1 = JPEG)
// 13..15 reserved
// ---------------------------
struct __attribute__((packed)) ImageHeader {
  char magic[4];
  uint32_t jpg_len;
  uint16_t width;
  uint16_t height;
  uint8_t format;
  uint8_t reserved[3];
};

String cmdBuffer;
framesize_t currentFrameSize = FRAMESIZE_VGA;   // Start small for Bluetooth reliability
int currentJpegQuality = DEFAULT_JPEG_QUALITY;

String btMacAddress() {
  const uint8_t *mac = esp_bt_dev_get_address();
  if (!mac) {
    return "UNKNOWN";
  }

  char buffer[18];
  snprintf(
    buffer,
    sizeof(buffer),
    "%02X:%02X:%02X:%02X:%02X:%02X",
    mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]
  );
  return String(buffer);
}

void applySensorTuning(sensor_t *s) {
  if (!s) return;

  s->set_quality(s, currentJpegQuality);
  s->set_brightness(s, 0);
  s->set_contrast(s, 0);
  s->set_saturation(s, 0);
  s->set_sharpness(s, 1);
  s->set_denoise(s, 0);
  s->set_special_effect(s, 0);
  s->set_whitebal(s, 1);
  s->set_awb_gain(s, 1);
  s->set_wb_mode(s, 0);
  s->set_exposure_ctrl(s, 1);
  s->set_aec2(s, 1);
  s->set_ae_level(s, 0);
  s->set_gain_ctrl(s, 1);
  s->set_agc_gain(s, 0);
  s->set_gainceiling(s, GAINCEILING_16X);
  s->set_bpc(s, 1);
  s->set_wpc(s, 1);
  s->set_raw_gma(s, 1);
  s->set_lenc(s, 1);
  s->set_colorbar(s, 0);
  s->set_framesize(s, currentFrameSize);
}

bool initCamera() {
  camera_config_t config = {};
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer   = LEDC_TIMER_0;

  config.pin_d0       = Y2_GPIO_NUM;
  config.pin_d1       = Y3_GPIO_NUM;
  config.pin_d2       = Y4_GPIO_NUM;
  config.pin_d3       = Y5_GPIO_NUM;
  config.pin_d4       = Y6_GPIO_NUM;
  config.pin_d5       = Y7_GPIO_NUM;
  config.pin_d6       = Y8_GPIO_NUM;
  config.pin_d7       = Y9_GPIO_NUM;

  config.pin_xclk     = XCLK_GPIO_NUM;
  config.pin_pclk     = PCLK_GPIO_NUM;
  config.pin_vsync    = VSYNC_GPIO_NUM;
  config.pin_href     = HREF_GPIO_NUM;

  config.pin_sscb_sda = SIOD_GPIO_NUM;
  config.pin_sscb_scl = SIOC_GPIO_NUM;

  config.pin_pwdn     = PWDN_GPIO_NUM;
  config.pin_reset    = RESET_GPIO_NUM;

  config.xclk_freq_hz = 12000000;         // Important for this OV5640 board style
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size   = currentFrameSize;
  config.jpeg_quality = currentJpegQuality;
  config.fb_count     = psramFound() ? 2 : 1;

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Camera init failed: 0x%x\n", err);
    return false;
  }

  sensor_t *s = esp_camera_sensor_get();
  applySensorTuning(s);

  return true;
}

bool setFrameSizeByName(const String &name) {
  sensor_t *s = esp_camera_sensor_get();
  if (!s) return false;

  framesize_t newSize;
  if (name == "QVGA")       newSize = FRAMESIZE_QVGA;    // 320x240
  else if (name == "VGA")   newSize = FRAMESIZE_VGA;     // 640x480
  else if (name == "SVGA")  newSize = FRAMESIZE_SVGA;    // 800x600
  else if (name == "XGA")   newSize = FRAMESIZE_XGA;     // 1024x768
  else if (name == "SXGA")  newSize = FRAMESIZE_SXGA;    // 1280x1024
  else if (name == "UXGA")  newSize = FRAMESIZE_UXGA;    // 1600x1200
  else if (name == "QXGA")  newSize = FRAMESIZE_QXGA;    // 2048x1536
  else if (name == "QSXGA") newSize = FRAMESIZE_QSXGA;   // 2560x1920
  else return false;

  if (s->set_framesize(s, newSize) != 0) {
    return false;
  }

  currentFrameSize = newSize;
  applySensorTuning(s);
  return true;
}

bool setJpegQualityValue(int quality) {
  sensor_t *s = esp_camera_sensor_get();
  if (!s) return false;
  if (quality < 4 || quality > 63) return false;

  if (s->set_quality(s, quality) != 0) {
    return false;
  }

  currentJpegQuality = quality;
  return true;
}

bool sendAllBT(const uint8_t *data, size_t len) {
  size_t offset = 0;
  while (offset < len) {
    size_t chunk = min(BT_CHUNK_SIZE, len - offset);
    size_t written = SerialBT.write(data + offset, chunk);
    if (written != chunk) {
      return false;
    }
    offset += written;
    delay(2);
  }
  return true;
}

void sendTextReply(const String &msg) {
  SerialBT.print(msg);
  SerialBT.print("\n");
}

void captureAndSendImage() {
  // Drop a couple of frames after recent sensor changes so the next JPEG
  // reflects the requested size/exposure settings instead of stale buffers.
  for (int i = 0; i < 2; ++i) {
    camera_fb_t *stale = esp_camera_fb_get();
    if (stale) {
      esp_camera_fb_return(stale);
    }
    delay(60);
  }

  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) {
    sendTextReply("ERR CAPTURE");
    Serial.println("Capture failed");
    return;
  }

  if (fb->format != PIXFORMAT_JPEG) {
    esp_camera_fb_return(fb);
    sendTextReply("ERR NOT_JPEG");
    Serial.println("Frame is not JPEG");
    return;
  }

  ImageHeader hdr;
  hdr.magic[0] = 'I';
  hdr.magic[1] = 'M';
  hdr.magic[2] = 'G';
  hdr.magic[3] = '1';
  hdr.jpg_len  = static_cast<uint32_t>(fb->len);
  hdr.width    = static_cast<uint16_t>(fb->width);
  hdr.height   = static_cast<uint16_t>(fb->height);
  hdr.format   = 1;
  hdr.reserved[0] = 0;
  hdr.reserved[1] = 0;
  hdr.reserved[2] = 0;

  Serial.printf("Sending JPEG: %u bytes, %ux%u\n",
                (unsigned)fb->len,
                (unsigned)fb->width,
                (unsigned)fb->height);

  if (!sendAllBT(reinterpret_cast<const uint8_t*>(&hdr), sizeof(hdr))) {
    esp_camera_fb_return(fb);
    sendTextReply("ERR HDR_SEND");
    return;
  }

  if (!sendAllBT(fb->buf, fb->len)) {
    esp_camera_fb_return(fb);
    sendTextReply("ERR IMG_SEND");
    return;
  }

  esp_camera_fb_return(fb);
  sendTextReply("OK SNAP_DONE");
}

void processCommand(String cmd) {
  cmd.trim();
  cmd.toUpperCase();

  if (cmd.length() == 0) return;

  Serial.printf("BT CMD: %s\n", cmd.c_str());

  if (cmd == "PING") {
    sendTextReply("PONG");
    return;
  }

  if (cmd == "SNAP") {
    captureAndSendImage();
    return;
  }

  if (cmd.startsWith("SIZE ")) {
    String sizeName = cmd.substring(5);
    sizeName.trim();

    if (setFrameSizeByName(sizeName)) {
      sendTextReply("OK SIZE " + sizeName);
    } else {
      sendTextReply("ERR BAD_SIZE");
    }
    return;
  }

  if (cmd.startsWith("QUALITY ")) {
    String valueText = cmd.substring(8);
    valueText.trim();
    int quality = valueText.toInt();

    if (setJpegQualityValue(quality)) {
      sendTextReply("OK QUALITY " + String(quality));
    } else {
      sendTextReply("ERR BAD_QUALITY");
    }
    return;
  }

  if (cmd == "INFO") {
    sensor_t *s = esp_camera_sensor_get();
    if (s) {
      String info = "OK INFO PID=0x" + String(s->id.PID, HEX) +
                    " SIZE=" + String(static_cast<int>(currentFrameSize)) +
                    " QUALITY=" + String(currentJpegQuality);
      sendTextReply(info);
    } else {
      sendTextReply("ERR NO_SENSOR");
    }
    return;
  }

  sendTextReply("ERR UNKNOWN_CMD");
}

void setup() {
  Serial.begin(115200);
  delay(1000);

  Serial.println();
  Serial.println("Booting ESP32 OV5640 Bluetooth camera...");

  if (!initCamera()) {
    Serial.println("Camera init failed. Stopping here.");
    while (true) {
      delay(1000);
    }
  }

  if (!SerialBT.begin(BT_DEVICE_NAME)) {
    Serial.println("Bluetooth start failed.");
    while (true) {
      delay(1000);
    }
  }

  SerialBT.setPin(BT_PIN_CODE, strlen(BT_PIN_CODE));
  esp_bt_gap_set_scan_mode(ESP_BT_CONNECTABLE, ESP_BT_GENERAL_DISCOVERABLE);

  Serial.println("Bluetooth started.");
  Serial.printf("Device name: %s\n", BT_DEVICE_NAME);
  Serial.printf("Bluetooth MAC: %s\n", btMacAddress().c_str());
  Serial.printf("PIN code: %s\n", BT_PIN_CODE);
  Serial.println("Scan mode: connectable + discoverable");
  Serial.printf("Default JPEG quality: %d\n", currentJpegQuality);
  Serial.println("Commands: PING, INFO, SIZE QVGA|VGA|SVGA|XGA|SXGA|UXGA|QXGA|QSXGA, QUALITY 4..63, SNAP");
}

void loop() {
  while (SerialBT.available()) {
    char c = static_cast<char>(SerialBT.read());

    if (c == '\n' || c == '\r') {
      if (cmdBuffer.length() > 0) {
        processCommand(cmdBuffer);
        cmdBuffer = "";
      }
    } else {
      if (cmdBuffer.length() < 128) {
        cmdBuffer += c;
      } else {
        cmdBuffer = "";
        sendTextReply("ERR CMD_TOO_LONG");
      }
    }
  }

  delay(5);
}
