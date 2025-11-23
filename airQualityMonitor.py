import serial
import time
import subprocess

timestamp_start = time.strftime('%Y-%m-%d_%H:%M:%S')

# === CONFIG ===
PORT = "/dev/ttyUSB0"   # COM port for the AirMaster AM7P
BAUDRATE = 19200
SEND_INTERVAL = 2.0     # send interval (seconds)
READ_POLL_INTERVAL = 0.5  # interval to poll for incoming data
#LOG_FILE = "/home/chiptamper/chiptamper/data/air_quality_monitor_" + timestamp_start + ".csv"
LOG_FILE = "/home/chiptamper/ecresearch/air_quality/air_quality_monitor_" + timestamp_start + ".csv"
# ==============

# need to send this exact sequence of bits to alert the
# air quality monitor to send data, couldn't tell you what
# this does but I got it by sniffing the COM port
HEX_CMD = "55 CD 47 00 00 00 00 00 00 01 69 0D 0A"
CMD_BYTES = bytes.fromhex(HEX_CMD)

# this function is giving permissions when using root and chiptamper user
def change_logfile_permissions():
   subprocess.run(["sudo", "touch", LOG_FILE])
   subprocess.run(["sudo", "chown", "chiptamper:chiptamper", LOG_FILE])

# read available data from the serial port
def read_available(ser):
    try:
        n = ser.in_waiting
        if n and n > 0:
            data = ser.read(n)
            return data
        return None
    except Exception as e:
        print("Serial read error:", e)
        return None

# parse data from the air quality monitor
def parse_data(data):
    if len(data) != 40:
        print(f"Data length is incorrect. Expected 40, got {len(data)}.")
        return None
    
    # extract individual data fields based on the positions in the protocol
    parsed = {}
    
    # data values
    parsed['PM2.5'] = (data[1] << 8 | data[2]) / 1000.0  # data1 High + Low
    parsed['PM10'] = (data[3] << 8 | data[4]) / 1000.0  # data2 High + Low
    parsed['Formaldehyde'] = (data[5] << 8 | data[6]) / 1000.0  # data3 High + Low
    parsed['VOCs'] = (data[7] << 8 | data[8]) / 1000.0  # data4 High + Low
    parsed['CO2'] = (data[9] << 8 | data[10])  # data5 High + Low (no division)
    parsed['Temperature'] = (data[11] << 8 | data[12]) / 100.0  # data6 High + Low
    parsed['Humidity'] = (data[13] << 8 | data[14]) / 100.0  # data7 High + Low
    
    # battery info
    parsed['Battery Status'] = "Charging" if data[15] == 0x01 else "Using Battery"
    parsed['Battery Power'] = f"{data[16]} grid(s)"  # 0x01 is 1 grid, 0x04 is up to 4 grids
    
    # cumulative running time and particle count
    parsed['Cumulative Running Time (hrs)'] = data[17]
    # parsed['Particle Counts'] = {
    #     'Greater than 0.3um': data[19],
    #     'Greater than 0.5um': data[21],
    #     'Greater than 1um': data[23],
    #     'Greater than 2.5um': data[25],
    #     'Greater than 5um': data[27],
    #     'Greater than 10um': data[29]
    #}
    
    # extract checksum (last 2 bytes are the checksum high and low)
    checksum_calculated = sum(data[:38]) & 0xFFFF  # checksum based on the first 38 bytes
    checksum_received = (data[38] << 8) | data[39]  # the checksum bytes are 39th and 40th (index 38 and 39)
    parsed['Checksum Valid'] = checksum_calculated == checksum_received
    
    return parsed

# log data to CSV file
def log_to_file(parsed_data):
    timestamp = time.strftime('%Y-%m-%d_%H:%M:%S')
    
    # open the log file in append mode
    with open(LOG_FILE, 'a') as log_file:
        # write the header if it's the first entry (check if file is empty)
        if log_file.tell() == 0:
            header = (
                "Timestamp,PM2.5,PM10,Formaldehyde,VOCs,CO2,Temperature,Humidity,"
                "Battery Status,Battery Power,Cumulative Running Time (hrs),"
                #"Greater than 0.3um,Greater than 0.5um,Greater than 1um,Greater than 2.5um,"
                #"Greater than 5um,Greater than 10um,"
                "Checksum Valid\n"
            )
            log_file.write(header)
        
        # write the parsed data to the file
        log_file.write(f"{timestamp},"
                       f"{parsed_data['PM2.5']},"
                       f"{parsed_data['PM10']},"
                       f"{parsed_data['Formaldehyde']},"
                       f"{parsed_data['VOCs']},"
                       f"{parsed_data['CO2']},"
                       f"{parsed_data['Temperature']},"
                       f"{parsed_data['Humidity']},"
                       f"{parsed_data['Battery Status']},"
                       f"{parsed_data['Battery Power']},"
                       f"{parsed_data['Cumulative Running Time (hrs)']},"
                    #    f"{parsed_data['Particle Counts']['Greater than 0.3um']},"
                    #    f"{parsed_data['Particle Counts']['Greater than 0.5um']},"
                    #    f"{parsed_data['Particle Counts']['Greater than 1um']},"
                    #    f"{parsed_data['Particle Counts']['Greater than 2.5um']},"
                    #    f"{parsed_data['Particle Counts']['Greater than 5um']},"
                    #    f"{parsed_data['Particle Counts']['Greater than 10um']},"
                       f"{parsed_data['Checksum Valid']}\n")

# main function
def main():
    print(f"opening {PORT} @ {BAUDRATE} baud...")
    ser = serial.Serial(PORT, BAUDRATE, timeout=0)
    time.sleep(12)  # give device time to settle
    # time might be overkill but the device resets anytime you
    # open or close the COM port
    
    change_logfile_permissions()

    print(f"sending: {HEX_CMD} every {SEND_INTERVAL} second(s). Ctrl-C to stop.")
    next_send = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            # if it's time (or past time) to send, send and schedule next
            if now >= next_send:
                try:
                    ser.write(CMD_BYTES)
                    ser.flush()
                    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] sent: {HEX_CMD}")
                except Exception as e:
                    print("serial write error:", e)
                # schedule next send
                next_send += SEND_INTERVAL
                # if we drifted far, re-sync to now + interval
                if next_send < now:
                    next_send = now + SEND_INTERVAL

            # read incoming data and parse it
            data = read_available(ser)
            if data:
                parsed_data = parse_data(data)
                if parsed_data:
                    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Parsed Data: {parsed_data}")
                    log_to_file(parsed_data)  # log parsed data to file

            # sleep a bit to avoid 100% CPU; keeps latency low for reads
            time.sleep(READ_POLL_INTERVAL)

    except KeyboardInterrupt:
        print("\nInterrupted by user — closing port.")
    finally:
        try:
            ser.close()
        except:
            pass

if __name__ == "__main__":
    main()
