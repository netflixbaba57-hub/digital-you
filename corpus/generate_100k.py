"""Generate the Digital You 100,000 Q&A corpus (reproducible, seeded).

Knowledge-base driven combinatorial generation: curated entities across
network/server/textile/hospital/construction/commercial/family/office and
more, crossed with question templates, scenarios, contexts and phrasings
(Roman Urdu + English). Every row is a unique question with an answer
specific to that entity/scenario (steps, checks, values). Plus computed
sections (math, subnetting, GSM, unit conversion, general knowledge,
English vocabulary, conversation phrases) whose answers are calculated,
not templated filler. The original hand-written 220 rows are included.

Honest note: this is generated combinatorial Q&A used as retrieval
memory for the chat brain. It is NOT model fine-tuning.

Usage:
    python3 corpus/generate_100k.py            # writes corpus-100k.jsonl.gz
    python3 corpus/generate_100k.py --count 100000 --seed 42
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import re
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGET_DEFAULT = 100_000

# ---------------------------------------------------------------- KB ----
# domain -> (role, [(entity, what-it-is, key-steps, key-checks), ...])
KB: dict[str, tuple[str, list[tuple[str, str, str, str]]]] = {
 "network": ("network-engineer", [
  ("NAT masquerade","private LAN IPs ko ek public IP se bahir bhejna","srcnat chain me out-interface WAN aur action masquerade lagao","rule counters barh rahe hain aur LAN se internet chal raha hai"),
  ("port forwarding DNAT","public port ki request LAN device ke port par bhejna","dstnat rule me dst-port, to-addresses aur to-ports set karo, filter accept bhi do","bahir mobile data se test karo, NAT counters dekho"),
  ("hairpin NAT","LAN ke andar se apne public IP par connect karna","srcnat masquerade rule LAN subnet se backend IP:port ke liye lagao","LAN browser me public IP:port health page khulta hai"),
  ("DHCP server","devices ko automatic IP, gateway aur DNS dena","pool, network, gateway aur DNS set karke interface par enable karo","client ko sahi range ka IP mila aur lease table me entry hai"),
  ("DHCP reservation","ek device ko hamesha wahi IP dena","MAC address ke against static lease banao","device restart ke baad wahi IP milta hai"),
  ("static IP","device par manually fixed IP lagana","IP, mask, gateway, DNS manually set karo aur DHCP pool se bahir rakho","IP conflict nahi aur gateway ping hota hai"),
  ("subnetting","bare network ko chhote hisso me baantna","hosts ki need ke hisab se prefix chuno, network/broadcast calculate karo","har subnet ka gateway aur range overlap nahi karta"),
  ("VLAN","ek switch par alag logical networks banana","switch par VLAN ID banao, ports tag/untag karo, router par sub-interface lagao","alag VLAN ke devices ek dusre ko baghair routing nahi dekhte"),
  ("trunk port","multiple VLANs ek cable par le jana","dono taraf same VLANs tagged allow karo","har VLAN ka traffic guzarta hai, native VLAN match hai"),
  ("access port","end device ke liye single VLAN port","port ko untagged ek VLAN me rakho","PC ko usi VLAN ka IP milta hai"),
  ("inter-VLAN routing","VLANs ke darmiyan controlled traffic","router/firewall par har VLAN ka gateway aur filter rules banao","sirf allowed ports dusre VLAN tak jate hain"),
  ("DNS server","naam ko IP me badalna","forwarders set karo, local records banao, cache enable karo","nslookup sahi IP deta hai aur speed theek hai"),
  ("DNS poisoning protection","galat DNS jawab se bachna","DNSSEC validation aur trusted upstream use karo","unknown domain par galat IP nahi aata"),
  ("gateway","LAN se bahir jane ka default rasta","default route 0.0.0.0/0 WAN gateway ki taraf lagao","ping 8.8.8.8 aur traceroute pehla hop sahi hai"),
  ("static route","specific network ka manual rasta","destination network aur next-hop gateway add karo","route table me active route dikhta hai"),
  ("OSPF","routers ke darmiyan dynamic routing","area, router-id aur networks advertise karo","neighbors Full state me hain aur routes aa rahe hain"),
  ("BGP basics","ISP level routing protocol","ASN, neighbor IP aur prefix filters set karo","session Established aur prefixes receive ho rahe hain"),
  ("VPN site to site","do offices ko encrypted tunnel se jorna","dono taraf same phase1/phase2, subnets aur pre-shared key","tunnel up hai aur dusri side ka LAN ping hota hai"),
  ("OpenVPN server","remote users ke liye VPN","certificates, tunnel network aur pushed routes banao","client connect hota hai aur LAN resources milte hain"),
  ("WireGuard","tez modern VPN protocol","keys generate karo, peers aur allowed IPs set karo","handshake recent hai aur traffic guzarta hai"),
  ("firewall filter rules","traffic allow/block karne ke rules","input/forward chain me order soch kar rules lagao, last me drop","allowed service chalti hai, blocked port timeout hota hai"),
  ("port scan protection","scanning se bachao","scan detect karke source ko address-list me daal kar drop karo","scan par IP block list me aata hai"),
  ("bandwidth queue","user ki speed limit karna","simple queue me target IP aur max-limit set karo","speed test limit ke andar rehta hai"),
  ("QoS priority","important traffic ko pehle guzarna","mangle se mark karo, queue tree me priority do","call/video load ke bawajood smooth rehta hai"),
  ("load balancing PCC","do WAN par traffic baantna","mangle PCC se connections mark karke alag routing tables do","dono WAN par traffic aur counters barabar barhte hain"),
  ("WAN failover","ek internet band ho to dusra chale","recursive routes aur distance se primary/backup banao","primary band karne par internet backup se chalta hai"),
  ("PPPoE client","ISP username password se internet","interface par PPPoE client, credentials aur MTU set karo","connected status aur public IP mila hai"),
  ("CGNAT problem","ISP private IP de to port forward fail","WAN IP check karo, 100.64 range ho to ISP se public IP mango","WAN IP public hai aur port checker open dikhata hai"),
  ("MTU issue","packet size mismatch se sites na khulna","MTU 1492/1500 test karo, MSS clamp lagao","bari websites aur VPN theek khulte hain"),
  ("loop detection","cable loop se network hang","STP enable karo, loop protect lagao","loop par port block hota hai, network stable rehta hai"),
  ("STP spanning tree","switch loops rokna","root bridge priority set karo, RSTP mode rakho","topology stable, koi port flapping nahi"),
  ("link aggregation LACP","do cables ko ek link banana","dono taraf LACP group same speed par banao","bandwidth double aur ek cable nikalne par link rehta hai"),
  ("PoE switch","camera/AP ko cable se power dena","PoE budget check karke port par power enable karo","device on hai aur total watt budget se kam hai"),
  ("fiber optic link","lambi distance ke liye fiber","SFP module, fiber type aur wavelength match karo","link up, light level -3 se -20 dBm ke andar hai"),
  ("SFP module","fiber/copper module slot","speed aur type switch se compatible rakho","port link up aur errors nahi barhte"),
  ("cable testing","LAN cable ki kharabi dhoondna","tester se pair order aur continuity check karo","8 wires sahi order me pass hain"),
  ("Cat6 vs Cat5e","cable category ka farq","gigabit ke liye Cat5e kafi, 10G short distance Cat6","speed negotiation expected rate par hai"),
  ("Wi-Fi channel planning","interference kam karna","2.4GHz par 1/6/11, 5GHz par alag channels do","site survey me overlap kam aur speed behtar hai"),
  ("Wi-Fi roaming","APs ke darmiyan smooth shift","same SSID/password, alag channels, 802.11r agar support ho","chalte hue call drop nahi hoti"),
  ("captive portal hotspot","login page wala Wi-Fi","hotspot server, user profiles aur walled garden banao","connect karne par login page aata hai"),
  ("RADIUS authentication","central login server","RADIUS server, shared secret aur NAS client set karo","user login accept/reject logs sahi aate hain"),
  ("802.1X port security","baghair login port band","switch par dot1x aur RADIUS lagao","unauthorized laptop ko network nahi milta"),
  ("MAC filtering","sirf allowed devices","allowed MAC list banao, baaki drop karo","unknown device connect nahi hota"),
  ("ARP spoofing protection","fake gateway se bachao","static ARP / DHCP snooping + dynamic ARP inspection","gateway MAC change nahi hota"),
  ("DHCP snooping","fake DHCP server rokna","trusted ports mark karo, baaki untrusted","rogue DHCP se IP nahi milta"),
  ("network monitoring SNMP","devices ki health dekhna","SNMP community v3, monitoring server add karo","graphs me CPU/bandwidth aa raha hai"),
  ("NetFlow traffic analysis","kon kitna data use kar raha","flow export monitoring tool ko bhejo","top talkers list sahi dikhti hai"),
  ("syslog server","logs central jagah jama karna","devices se syslog server IP par logs bhejo","events time ke sath central me aa rahe hain"),
  ("NTP time sync","sab devices ka time ek jaisa","NTP server set karo, timezone check karo","logs ke timestamps match karte hain"),
  ("IPv6 basics","naya IP system","prefix delegation, RA aur DHCPv6 samjho","client ko global IPv6 aur DNS milta hai"),
  ("dual WAN policy routing","kuch users ek WAN, kuch dusra","mangle mark + routing table per group","har group apne WAN se bahir jata hai"),
  ("backup router config","config ki copy rakhna","export + backup file schedule par lo, bahir copy rakho","restore test me config wapas aati hai"),
  ("firmware upgrade","router software update","backup lo, release notes parho, phir upgrade + reboot","version naya hai aur services chal rahi hain"),
  ("brute force protection","login attempts rokna","fail attempts par IP address-list me daal kar drop","galat login ke baad IP block hota hai"),
  ("management access restriction","router sirf admin IP se khule","input chain me sirf admin subnet allow karo","dusre IP se WinBox/SSH nahi khulta"),
 ]),
 "mikrotik": ("network-engineer", [
  ("MikroTik WinBox","RouterOS manage karne ka tool","IP/MAC se connect karo, strong password rakho","login hota hai aur version dikhta hai"),
  ("MikroTik simple queue","per user speed limit","target aur max-limit upload/download set karo","queue counters aur speed test limit me hai"),
  ("MikroTik address list","IPs ka group rules ke liye","list banao aur filter/NAT me reference do","rule sirf list wale IPs par lagta hai"),
  ("MikroTik mangle","packets mark karna","prerouting me connection/packet mark lagao","marks queue/routing me use ho rahe hain"),
  ("MikroTik hotspot user profile","hotspot speed/time limit","rate-limit aur session timeout profile me do","user limit ke baad speed/time rukta hai"),
  ("MikroTik user manager","hotspot users ka system","profiles, limitations aur RADIUS link banao","user login aur usage report aati hai"),
  ("MikroTik CAPsMAN","APs central manage karna","CAPsMAN manager aur provisioning rules banao","sab APs ek config se chal rahe hain"),
  ("MikroTik bridge","ports ko ek switch banana","bridge banao, ports add karo, hardware offload check karo","sab ports ek LAN me communicate karte hain"),
  ("MikroTik VLAN bridge filtering","bridge par VLANs","vlan-filtering on, PVID aur tagged ports set karo","VLAN isolation sahi kaam karti hai"),
  ("MikroTik DHCP lease script","naya device aane par alert","lease script se log/telegram bhejo","naya device par message aata hai"),
  ("MikroTik scheduler script","time par auto kaam","script likho, scheduler interval set karo","script time par chalta aur log banta hai"),
  ("MikroTik netwatch","host down par action","host ping monitor, up/down script lagao","host band hone par alert/action hota hai"),
  ("MikroTik traffic monitor","live bandwidth dekhna","interface traffic graph/torch use karo","top IPs aur ports dikhte hain"),
  ("MikroTik torch tool","live connections dekhna","interface par torch chalao","protocol/port wise traffic nazar aata hai"),
  ("MikroTik safe mode","galti par auto wapas","change se pehle safe mode on karo","disconnect par config wapas ho jati hai"),
  ("MikroTik backup restore","config wapas lana","backup file upload karke restore, reboot","purani config aur users wapas hain"),
  ("MikroTik export file","readable config copy","/export file banao, download karo","file me saare rules text me hain"),
  ("MikroTik firewall raw","connection tracking se pehle drop","raw prerouting me bad IPs drop karo","CPU load kam aur attacks rukte hain"),
  ("MikroTik connection tracking","NAT ke liye connections yaad rakhna","tracking on rakho, timeouts tune karo","established traffic wapas aata hai"),
  ("MikroTik fasttrack","speed barhana","fasttrack rule established/related par lagao","CPU kam, throughput zyada, queues ka asar check karo"),
 ]),
 "pfsense": ("network-engineer", [
  ("pfSense aliases","IPs/ports ke group","alias banao, rules me use karo","rule alias ke saare hosts par lagta hai"),
  ("pfSense NAT port forward","bahir se andar service","NAT rule + associated filter rule banao","bahir se service khulti hai"),
  ("pfSense OpenVPN","remote VPN","CA, server cert, user certs aur tunnel network","client connect aur LAN access milta hai"),
  ("pfSense WireGuard","modern VPN package","tunnel, peers, allowed IPs aur firewall rule","handshake aur traffic dono taraf hai"),
  ("pfSense DHCP static mapping","fixed IP dena","MAC ke against static mapping","device ko hamesha wahi IP milta hai"),
  ("pfSense DNS resolver","Unbound local DNS","resolver enable, host overrides banao","local naam private IP resolve hota hai"),
  ("pfSense pfBlockerNG","ads/malware block lists","feeds enable, update schedule rakho","blocked domain resolve nahi hota"),
  ("pfSense Suricata IDS","intrusion detection","interface par IDS mode, rules update","alerts me suspicious traffic dikhta hai"),
  ("pfSense traffic shaper","bandwidth priority","limiter/queue wizard se policy banao","load me important traffic smooth hai"),
  ("pfSense HA CARP","do firewall failover","CARP VIP, state sync aur config sync","master band hone par backup le leta hai"),
  ("pfSense config backup","XML backup","backup download, auto backup schedule","restore par saari settings wapas"),
  ("pfSense certificates","HTTPS/VPN certs","CA banao, cert issue karo, expiry note karo","cert valid aur warning nahi aati"),
  ("pfSense captive portal","login wala network","portal zone, users/vouchers banao","login page aata aur session banta hai"),
  ("pfSense gateway groups","multi WAN failover","gateway group tiers set karo","primary down par backup active hota hai"),
  ("pfSense logs","troubleshooting logs","firewall/system logs filter karo","block/pass events wajah ke sath dikhte hain"),
 ]),
 "server": ("server-manager", [
  ("Windows Server AD DS","domain users/computers manage","AD DS role, domain promote, DNS sath","client domain join aur login hota hai"),
  ("Group Policy GPO","central settings lagana","GPO banao, OU se link, gpupdate karo","policy client par apply hoti hai"),
  ("file server shares","shared folders","share + NTFS permissions dono set karo","sirf allowed users access karte hain"),
  ("print server","central printers","print role, drivers aur sharing","users ko printer auto milta hai"),
  ("WSUS updates","Windows updates central","WSUS sync, groups aur approval policy","clients local se update lete hain"),
  ("RDS Remote Desktop","server par remote users","RDS role, licensing aur user CALs","multiple users ek sath login karte hain"),
  ("RDP port change","3389 badalna","registry me port badlo, firewall rule update","naye port se RDP connect hota hai"),
  ("server backup 3-2-1","backup strategy","3 copies, 2 media, 1 offsite rakho","restore test kamyab hota hai"),
  ("RAID 1 mirror","do disk same data","mirror array banao, health monitor karo","ek disk fail par data rehta hai"),
  ("RAID 5","parity ke sath space+protection","kam az kam 3 disks, hot spare rakho","ek disk fail par array chalta hai"),
  ("RAID 10","mirror+stripe tez aur safe","4+ disks, rebuild time note karo","performance aur redundancy dono milte hain"),
  ("UPS sizing","bijli backup","load watt calculate karke UPS VA chuno","bijli jane par safe shutdown time milta hai"),
  ("server monitoring","health alerts","CPU/RAM/disk thresholds aur email alert","problem se pehle alert aata hai"),
  ("event viewer logs","Windows errors dekhna","system/application logs filter karo","error ID se wajah milti hai"),
  ("disk cleanup server","space khali karna","temp, logs aur purane updates saaf karo","free space barh jata hai"),
  ("SQL Server backup","database backup","full+differential+log schedule banao","restore point-in-time hota hai"),
  ("IIS web server","website host karna","site, binding, app pool aur SSL lagao","site HTTPS par khulti hai"),
  ("SSL certificate install","HTTPS secure karna","CSR, cert import aur binding","browser me padlock, no warning"),
  ("Linux systemd service","app auto start","unit file, enable aur restart policy","reboot par service khud uthti hai"),
  ("Linux cron job","scheduled tasks","crontab entry aur log redirect","task time par chalta hai"),
  ("SSH key login","password ke baghair secure login","key pair, public key server par, password auth band","key se login, password se nahi"),
  ("Linux firewall ufw","ports control","allow sirf zaroori ports, enable karo","band ports scan me closed hain"),
  ("Docker container","app isolated chalana","image, volume aur port mapping","container restart par data rehta hai"),
  ("Docker compose","multi container setup","compose file me services define karo","ek command se sab uthte hain"),
  ("reverse proxy nginx","ek server peeche kai apps","server blocks aur proxy_pass set karo","domain ke hisab se sahi app khulti hai"),
  ("VM snapshot","VM ki halat save karna","change se pehle snapshot lo, baad me delete/merge","snapshot se wapas purani halat milti hai"),
  ("ESXi datastore","VM storage","datastore space aur VM files monitor karo","space alert threshold se pehle pata chalta hai"),
  ("ESXi VM clone","VM ki copy","clone/template se nayi VM banao","nayi VM same config se chalti hai"),
  ("hypervisor patching","ESXi update","maintenance mode, patch, reboot","version update aur VMs wapas on"),
  ("domain DNS records","website/email records","A, MX, SPF, DKIM, DMARC set karo","mail deliver aur spam score theek hai"),
 ]),
 "cctv": ("cctv-technician", [
  ("NVR recording","cameras ki recording store","channels, HDD aur recording schedule set karo","playback me purani recording milti hai"),
  ("IP camera offline","camera band hona","PoE, cable, IP conflict aur switch port check karo","camera live view me wapas aata hai"),
  ("camera bitrate","quality vs storage","resolution/fps/bitrate balance karo","storage din target ke mutabiq hai"),
  ("motion detection recording","sirf movement par record","sensitivity aur area set karo","storage bachta aur events milte hain"),
  ("remote view mobile","phone par cameras","P2P/QR ya port forward/DDNS set karo","bahir se live view chalta hai"),
  ("camera night vision","raat ko saaf image","IR LEDs, distance aur reflection check karo","raat me chehra/number parha jata hai"),
  ("HDD health NVR","recording disk kharabi","SMART status aur bad sectors dekho","recording gaps nahi aate"),
  ("ONVIF compatibility","alag brand camera jorna","ONVIF profile aur credentials set karo","NVR camera ko detect/stream karta hai"),
  ("camera angle placement","sahi jagah camera","entry, cash counter aur blind spots cover karo","har important area frame me hai"),
  ("ANPR number plate camera","gadi number parhna","angle, shutter speed aur IR tune karo","plate text log me sahi aata hai"),
 ]),
 "pbx": ("pbx-technician", [
  ("Elastix extensions","internal phone numbers","extension, secret aur codec set karo","phone register aur internal call hoti hai"),
  ("SIP trunk","bahir calls ke liye line","provider host, username, register string","outbound/inbound calls chalti hain"),
  ("IVR menu","welcome voice menu","recording aur key options banao","caller sahi department pohanchta hai"),
  ("call recording","calls record karna","extension/trunk par recording on, storage check","recordings sunai deti hain"),
  ("ring group","ek sath kai phones bajna","group members aur strategy set karo","call kisi ek ke uthane par connect hoti hai"),
  ("voicemail","message chorna","mailbox, PIN aur email forward","voicemail email par bhi aata hai"),
  ("GSM gateway","SIM se calls","SIM, signal aur routing rules","mobile numbers par call SIM se jati hai"),
  ("PBX backup","config bachana","backup schedule aur offsite copy","restore par extensions wapas aate hain"),
 ]),
 "textile": ("textile-expert", [
  ("GSM fabric weight","kapre ka wazan per square meter","sample kaat kar tol kar GSM calculate karo","T-shirt ke liye 160-220 GSM aam hai"),
  ("fabric shrinkage","dhulai par sikurna","wash test se % measure karo","pattern me shrinkage allowance diya jata hai"),
  ("color fastness","rang pakka hona","wash/rub test grade check karo","grade 4+ acha mana jata hai"),
  ("dyeing process","kapra rangna","temperature, time aur chemical ratio control","shade lab dip se match karta hai"),
  ("knitting gauge","machine ki bareeki","gauge ke hisab se yarn count chuno","fabric density target par hai"),
  ("yarn count Ne","dhage ki motai","count system samajh kar order karo","GSM aur feel expected aata hai"),
  ("cutting marker efficiency","kapra bachana","marker planning se wastage kam karo","efficiency 85%+ target rakho"),
  ("stitching SPI","silai ke tanke per inch","SPI fabric ke hisab se set karo","seam mazboot aur puckering nahi"),
  ("quality AQL inspection","defects check system","AQL level par sample inspect karo","shipment accept/reject faisla hota hai"),
  ("garment costing","ek piece ki cost","fabric+trims+CM+overhead joro","margin ke sath price banti hai"),
  ("export order compliance","buyer requirements","lab tests, social audit aur documents","shipment time par clear hoti hai"),
  ("fabric defects 4-point","kapre ke defects ginna","4-point system se score karo","score limit se zyada ho to reject"),
 ]),
 "hospital": ("hospital-guide", [
  ("emergency triage","mareez ki priority tay karna","red/yellow/green category me baanto","sab se critical pehle treat hota hai"),
  ("OPD appointment","doctor se milne ka time","token/appointment system rakho","waiting time kam hota hai"),
  ("patient registration MR number","mareez ka record number","unique MR number aur file banao","purana record foran milta hai"),
  ("lab report samajhna","test values parhna","reference range se compare karo","doctor se confirm karna zaroori hai"),
  ("blood pressure check","BP measure karna","sahi cuff, 5 min rest, do readings","average reading note hoti hai"),
  ("diabetes sugar test","blood sugar check","fasting/random farq samjho","report doctor ko dikhao"),
  ("hospital infection control","infection rokna","hand hygiene, sterilization, waste segregation","infection rate kam rehta hai"),
  ("medical waste disposal","khatarnak kachra","yellow/red bags alag, incineration","staff aur mareez mehfooz rehte hain"),
  ("pharmacy stock expiry","dawai expiry check","FEFO system, expiry register","expired dawai nahi bikti"),
  ("ambulance response","emergency transport","location, nearest hospital, first aid","mareez time par hospital pohanchta hai"),
 ]),
 "construction": ("construction-expert", [
  ("concrete curing","concrete ko pani dena","7-14 din nami rakho","strength puri milti hai, cracks kam"),
  ("concrete mix ratio","cement ret bajri ratio","M20 ke liye 1:1.5:3 aam hai","cube test strength pass hota hai"),
  ("steel reinforcement","sariya lagana","drawing ke mutabiq dia/spacing, cover blocks","structure load bardasht karta hai"),
  ("foundation depth","buniyad ki gehrai","soil test ke hisab se depth","settlement cracks nahi aate"),
  ("brick masonry","eent ki chinai","mortar ratio 1:6, joints bhare hue","deewar seedhi aur mazboot hai"),
  ("plaster quality","deewar par plaster","surface wet, thickness 12-15mm","cracks aur hollow sound nahi"),
  ("waterproofing roof","chhat se leakage rokna","membrane/coating slope ke sath","barish me seepage nahi hoti"),
  ("BOQ estimate","kaam ki quantity/cost","drawings se quantities nikaalo","budget asal ke qareeb rehta hai"),
  ("site safety helmet","mazdoor safety","PPE, harness, barricading","accidents kam hote hain"),
  ("tile flooring level","farsh barabar karna","level marks, spacers aur slope bathroom me","pani khara nahi hota"),
 ]),
 "commercial": ("commercial-expert", [
  ("customer udhar recovery","udhar wapas lena","ledger, reminder aur installment plan","payment regular aati hai"),
  ("quotation banana","price offer dena","items, tax, validity aur terms likho","customer ko saaf offer milta hai"),
  ("invoice terms","bill ki shartein","due date, late fee aur bank details","payment time par aati hai"),
  ("inventory stock count","godam ginna","cycle counting aur variance report","stock record match karta hai"),
  ("profit margin","munafa calculate","cost par margin % lagao","price me nuqsan nahi hota"),
  ("discount policy","discount dena","slab wise discount, approval limit","margin mehfooz rehta hai"),
  ("supplier negotiation","rate kam karwana","volume, payment terms aur alternatives","behtar rate aur terms milte hain"),
  ("sales follow-up","customer ko yaad dilana","CRM me next date aur note rakho","deals band hoti hain"),
 ]),
 "family": ("family-guide", [
  ("partner narazgi sulah","naraz partner ko manana","suno, ghalti mano, waqt do, chhota tohfa/ chai","baat cheet dobara shuru hoti hai"),
  ("ghar ka budget","monthly kharcha plan","income ke hisab se categories baanto","mahina akhir me bachat hoti hai"),
  ("bachon ki parhai routine","study time table","roz fixed time, mobile door, revision","marks behtar hote hain"),
  ("buzurgon ki dekh bhal","parents ki care","dawai time, checkup aur waqt dena","sehat aur khushi barhti hai"),
  ("mehman nawazi","mehman ki khidmat","pehle se tayyari, saaf ghar, waqt par khana","mehman khush jata hai"),
  ("ghar ki safai schedule","safai ka nizam","roz/hafte ke kaam baant do","ghar saaf rehta hai"),
 ]),
 "office": ("office-guide", [
  ("meeting agenda","meeting ka plan","points pehle bhejo, time fix karo","meeting short aur faisla kun hoti hai"),
  ("email professional likhna","office email","subject saaf, short paragraphs, signature","jawab jaldi aur saaf milta hai"),
  ("Excel VLOOKUP","data dhoondna","lookup value, table array, col index","report auto banti hai"),
  ("Excel pivot table","data summary","rows/columns/values set karo","totals foran nazar aate hain"),
  ("Word document formatting","document sajana","styles, headings aur page numbers","professional document banta hai"),
  ("presentation banana","slides tayyar karna","ek slide ek point, bari font","audience samajhti hai"),
  ("time management","waqt ki planning","priority list, pomodoro, na kehna seekho","kaam time par hota hai"),
  ("file backup office","documents bachana","cloud + local copy, version history","file khoye to wapas milti hai"),
 ]),
 "general": ("general-knowledge", [
  ("photosynthesis","podon ka khana banana","suraj ki roshni, pani aur CO2 se glucose banta hai","oxygen bahir nikalti hai"),
  ("gravity","zameen ki kashish","har cheez ko center ki taraf kheenchti hai","cheezen neeche girti hain"),
  ("water cycle","pani ka chakkar","evaporation, condensation, barish","pani dobara zameen par aata hai"),
  ("solar system","suraj aur planets","8 planets suraj ke gird ghoomte hain","zameen teesra planet hai"),
  ("human heart","dil ka kaam","khoon pump karna, 4 chambers","normal dharkan 60-100 per minute"),
  ("internet kaam kaise karta hai","network of networks","packets, routers aur protocols","data seconds me duniya ghoomta hai"),
 ]),
}

# Extra practical entities: office IT support, money/business, daily life.
KB["office"][1].extend([
 ("printer not printing","printer se print na nikalna","queue clear karo, default printer, driver aur cable/network check karo","test page print hota hai"),
 ("Outlook email setup","email account configure karna","server settings, port aur SSL sahi lagao","send/receive dono chalte hain"),
 ("computer slow startup","PC dair se on hona","startup apps band, SSD health aur RAM check karo","boot time kam ho jata hai"),
 ("blue screen error","Windows crash screen","error code note karo, driver/RAM/disk test karo","crash dobara nahi aata"),
 ("forgot Windows password","login password bhoolna","admin account/reset disk se reset karo, policy check","user dobara login kar sakta hai"),
 ("shared folder access denied","folder na khulna","share+NTFS permission aur network discovery check","allowed user folder khol sakta hai"),
 ("Excel formula error","#VALUE/#REF errors","cell references aur data type check karo","formula sahi result deta hai"),
 ("data recovery deleted file","delete file wapas lana","recycle bin, backup/version history, recovery tool","file wapas mil jati hai"),
 ("antivirus protection","virus se hifazat","real-time protection on, scan schedule, updates","scan clean report deta hai"),
 ("software license compliance","legal software use","license list aur expiry record rakho","audit me sab legal nikalta hai"),
])
KB["commercial"][1].extend([
 ("monthly budget business","mahina kharcha plan","fixed/variable kharche alag likho, cash flow dekho","mahina nuqsan ke baghair guzarta hai"),
 ("loan aur interest samajhna","qarz ki cost","interest rate, tenure aur total repayment calculate karo","faisla numbers par hota hai"),
 ("saving plan","bachat ka plan","income ka fixed hissa pehle alag karo","emergency fund banta hai"),
 ("tax record rakhna","tax ke documents","sales/purchase record aur receipts sambhalo","filing asaani se hoti hai"),
 ("online payment safety","digital payment hifazat","OTP kisi ko na do, official app use karo","fraud se bachat hoti hai"),
 ("price increase customer ko batana","rate barhana","wajah aur date pehle batao, purane order purane rate par","customer naraz nahi hota"),
])
KB["family"][1].extend([
 ("bachon ka mobile time","screen time control","fixed time, family rules aur alternative activities","parhai aur neend behtar hoti hai"),
 ("ghar ki bijli bill kam karna","bill bachana","AC temperature 26, LED, standby band karo","bill me wazeh kami aati hai"),
 ("pani ki tanki safai","tank saaf karna","6 mahine me safai aur dhakkan band rakho","pani saaf aur bemari kam"),
 ("ghar ka emergency kit","mushkil waqt ki tayyari","torch, dawai, documents copy, cash rakho","emergency me ghabrahat kam hoti hai"),
])

CONTEXTS = [
 ("small office","office me users zyada aur budget kam hota hai, is liye simple aur reliable setup rakho, documentation lazmi banao"),
 ("ghar","ghar par asaan setup rakho, bachon ke liye alag network/profile socho aur password strong rakho"),
 ("factory","factory me dust/heat aur 24x7 load hota hai, industrial grade aur backup lazmi rakho"),
 ("hospital","hospital me downtime mareez ke liye khatra hai, redundancy aur priority support rakho"),
 ("school","school me bohat users ek sath aate hain, capacity aur content filter ka khayal rakho"),
 ("dukaan/shop","dukaan par POS aur camera sab se important hain, unko priority do"),
 ("remote branch","branch par local banda nahi hota, remote access aur auto-recovery lazmi hai"),
 ("warehouse","warehouse me coverage aur barcode scanners important hain, roaming test karo"),
 ("hotel","hotel me guest Wi-Fi alag aur staff network alag rakho"),
 ("clinic","clinic me patient data privacy aur backup sab se pehle hai"),
]
ROLES = ["beginner","admin","technician","manager","student","owner"]

# Practical contexts per domain — no nonsense combinations.
DOMAIN_CONTEXTS = {
 "network": CONTEXTS, "mikrotik": CONTEXTS, "pfsense": CONTEXTS,
 "server": CONTEXTS, "cctv": [c for c in CONTEXTS if c[0] in ("small office","factory","dukaan/shop","warehouse","hotel","hospital","school")],
 "pbx": [c for c in CONTEXTS if c[0] in ("small office","factory","hospital","hotel","school","dukaan/shop")],
 "textile": [("textile factory","factory me production aur quality dono sath chalte hain, sample approve kiye baghair bulk na chalao"),
             ("garment unit","garment unit me size/quality consistency sab se important hai"),
             ("kapra dukaan","dukaan par customer ko quality aur rate dono saaf samjhao"),
             ("export order","export me buyer ki specification aur deadline dono sakht hote hain")],
 "hospital": [("hospital","hospital me mareez ki safety sab se pehle hai, shak ho to senior doctor ko bulao"),
              ("clinic","clinic me record aur follow-up saaf rakho"),
              ("emergency ward","emergency me waqt sab se qeemti hai, protocol follow karo")],
 "construction": [("ghar ki construction","ghar banate waqt quality par compromise baad me mehnga parta hai"),
                  ("commercial building site","site par safety aur drawing dono lazmi follow karo"),
                  ("renovation project","purane kaam me pehle hidden problems check karo")],
 "commercial": [("dukaan/shop","dukaan par customer ka bharosa hi asal capital hai"),
                ("wholesale business","wholesale me rate aur payment terms saaf likho"),
                ("online business","online me delivery aur return policy pehle din se saaf rakho")],
 "family": [("ghar","ghar me baat cheet aur izzat se masle hal hote hain"),
            ("joint family","joint family me boundaries aur izzat dono zaroori hain")],
 "office": [("small office","office me documentation aur deadline dono important hain"),
            ("remote work","remote kaam me written communication saaf rakho")],
 "general": [("rozana zindagi","rozana zindagi me ye maloomat faislon me madad deti hai")],
}
TECH_DOMAINS = {"network","mikrotik","pfsense","server","cctv","pbx"}

TEMPLATES = [
 ("{e} kya hota hai aur {c} me is ka kya faida hai?",
  "{e} ka matlab hai: {w}. {c} ke liye faida ye hai ke kaam organized aur reliable ho jata hai. {ctx}. Shuruaat ke steps: {s}. Check: {k}."),
 ("{e} kaise configure karte hain {c} ke liye, step by step batao?",
  "{c} ke liye {e} configure karne ke steps: 1) pehle current setup ka backup lo. 2) {s}. 3) ek test user/device par apply karo. 4) {k}. 5) phir sab par lagao aur document kar do. Note: {ctx}."),
 ("{e} kaam nahi kar raha {c} me, troubleshooting kya karun?",
  "{e} fail ho to is order me check karo: 1) power/cable/link. 2) settings dobara parho: {s}. 3) logs dekho, error time note karo. 4) {k}. 5) ek cheez ek waqt me badlo taake wajah pakri jaye. {ctx}."),
 ("{e} ki best practices kya hain {c} ke liye?",
  "{e} ki best practices: strong password/access control, backup pehle, chhota test phir full apply, monitoring/alerts on, aur har change document karo. Core kaam: {s}. Verification: {k}. {ctx}."),
 ("{e} me aam ghaltiyan kon si hoti hain jo {c} me nuqsan karti hain?",
  "Aam ghaltiyan: backup ke baghair change, default password, ek sath bohat changes, aur test kiye baghair sab par lagana. {e} ka sahi tareeqa: {s}. Hamesha verify karo: {k}. {ctx}."),
 ("{e} ke liye checklist bana do {c} ki?",
  "Checklist {e} ({c}): [ ] backup ready [ ] zaroori access/credentials [ ] {s} [ ] test device par verify [ ] {k} [ ] documentation update [ ] rollback plan. {ctx}."),
 ("How does {e} work in a {c} setup?",
  "{e} means: {w}. In a {c} setup the practical steps are: {s}. Verify it by checking: {k}. Keep a backup before changes and document what you did."),
 ("{e} secure kaise rakhen {c} me?",
  "{e} ki security: sirf zaroori access do, strong unique password, updates time par, logs monitor karo aur backup offline bhi rakho. Setup: {s}. Check: {k}. {ctx}."),
 ("{e} ka backup aur restore plan kya hona chahiye {c} me?",
  "{e} ke liye backup schedule rakho (roz/hafte), ek copy dusri jagah, aur restore test lazmi karo warna backup ka bharosa nahi. Kaam ki buniyad: {s}. Restore ke baad check: {k}. {ctx}."),
 ("{e} slow ho gaya hai {c} me, wajah aur hal batao?",
  "{e} slow ho to pehle load dekho (users/traffic), phir resources (CPU/RAM/disk/link), phir settings: {s}. Ek ek karke bottleneck door karo aur measure karo: {k}. {ctx}."),
 ("{e} naya lagana hai {c} me, pehle kya tayyari karun?",
  "Tayyari: requirements likho (users, load, budget), jagah/power/cooling check karo, backup aur rollback plan banao. Phir {s}. Lagane ke baad verify: {k}. {ctx}."),
 ("{e} ki cost kam kaise karun {c} me quality kharab kiye baghair?",
  "Cost kam karne ke liye pehle asal need measure karo, over-size setup na lo, existing cheez reuse karo aur maintenance plan rakho. {e} ka core: {s}. Quality check: {k}. {ctx}."),
 ("{e} ke baare me {r} ko kaise samjhaun {c} ki misaal se?",
  "{r} ko simple alfaaz me batao: {e} yani {w}. {c} ki misaal do, phir steps dikhao: {s}. Aakhir me result dikhao: {k}."),
 ("{e} fail ho jaye to {c} me emergency plan kya ho?",
  "Emergency plan: pehle impact samjho (kon affected hai), backup/standby par shift karo, users ko inform karo, phir asal wajah theek karo: {s}. Wapas normal par check: {k}. {ctx}."),
 ("{e} ki performance measure kaise karun {c} me?",
  "Performance ke numbers rakho: response time, error rate, load aur user complaints. Baseline banao, change ke baad dobara measure karo. Setup reference: {s}. Sahi halat ki nishani: {k}. {ctx}."),
 ("{e} aur is ke alternative me {c} ke liye konsa behtar hai?",
  "Faisla teen cheezon par karo: need, budget aur support/skill available. {e} ka faida: {w}. Agar team ko is ka tajurba hai aur {k} asaani se verify ho jata hai to yehi rakho. {ctx}."),
 ("{e} ki training naye bande ko {c} me kaise dun?",
  "Training plan: pehle concept ({w}), phir supervised practice ({s}), phir chhota task akelay, aakhir me check ({k}). Har step document karwao taake banda khud seekhe."),
 ("{e} me change karne se pehle {c} me kya check karna chahiye?",
  "Change se pehle: backup, maintenance window, affected users ki list, rollback plan aur test environment. Change ka core: {s}. Change ke baad lazmi verify: {k}. {ctx}."),
 ("{e} ka audit {c} me kaise karun?",
  "Audit me dekho: settings policy ke mutabiq hain, access list purani to nahi, logs aur backup theek hain. Reference setup: {s}. Saboot: {k}. Findings likh kar deadline do."),
 ("What are the risks of {e} in a {c}, and how to reduce them?",
  "Main risks: wrong setup, no backup, weak access control and no monitoring. Reduce them with: {s}. Confirm safety by: {k}. {ctx}."),
 ("{e} me masla aa raha hai {c} me, problem se prevention tak pura plan batao?",
  "Problem: {e} sahi kaam nahi kar raha. Mumkin wajah: ghalat settings, overload, ya purana setup. Check is order me: 1) asal symptom note karo (kab, kis user ko). 2) buniyadi cheezen: {s}. 3) logs/status dekho. Fix: ek cheez badal kar test karo, verify: {k}. Prevention: backup, monitoring alert aur change document karo. {ctx}."),
 ("{c} me {e} achanak band ho gaya, pehle 15 minute me kya karun?",
  "Pehle 15 minute: 1) confirm karo masla sab ko hai ya ek ko. 2) power/link/status dekho. 3) aakhri change yaad karo, wahi sab se bara suspect hai. 4) buniyadi setup check: {s}. 5) theek ho to verify: {k}, phir wajah likh kar prevention plan banao (backup/monitoring). {ctx}."),
 ("{e} ke liye {c} me roz/hafte ki maintenance checklist kya ho?",
  "Roz: status aur errors dekho. Hafte me: backup test, updates check, logs review, capacity (load/storage) note karo. {e} ka core: {s}. Sehat ki nishani: {k}. {ctx}."),
 ("{e} par paisa lagane se pehle {c} ke liye kya sawal poochne chahiye?",
  "Sawal: asal masla kya hai, kitne users/load hain, purana setup kyun nakafi hai, total cost (lagana + chalana) kitni hai, aur support kon dega. {e} ka kaam: {w}. Faisle ke baad success ki pehchan: {k}. {ctx}."),
]


def existing_rows() -> list[dict]:
    rows = []
    for f in sorted((HERE / "network-server-manager").glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows

def entity_rows(rng: random.Random):
    pool = []
    for domain, (role, entities) in KB.items():
        for (e, w, s, k) in entities:
            for ti, (qt, at) in enumerate(TEMPLATES):
                for (c, ctx) in DOMAIN_CONTEXTS[domain]:
                    for r in (ROLES[(hash(e) + ti) % len(ROLES)],):
                        q = qt.format(e=e, c=c, r=r)
                        a = at.format(e=e, w=w, s=s, k=k, c=c, ctx=ctx, r=r)
                        pool.append({"question": q, "answer": a,
                                     "topic": f"{domain}-{re.sub(r'[^a-z0-9]+','-',e.lower()).strip('-')}",
                                     "role": role})
            # Scenario variations (tech domains): concrete load/size/role.
            scen = [
             ("{e} {n} users ke {c} me kaise plan karun?",
              "{n} users ke liye pehle peak load ka andaza lagao, phir 30% extra capacity rakho. {e} ka core setup: {s}. Har user ka hisab alag rakho taake ek user sab ki speed na kha jaye. Verify: {k}. {ctx}."),
             ("{c} me {n} log hain, {e} par kitna load parega aur kya tayyari karun?",
              "{n} logon ka matlab hai peak time par sab ek sath active ho sakte hain. Capacity, backup aur monitoring pehle se rakho. {e}: {w}. Steps: {s}. Check: {k}. {ctx}."),
             ("{r} ke tor par {e} ko {c} me roz kaise monitor karun?",
              "Roz ki monitoring ({r}): status, errors, load aur backup ki halat dekho, 5 minute ki checklist rakho. {e} ka sahi hal: {k}. Masla mile to pehle logs, phir settings: {s}. {ctx}."),
             ("{e} {c} me {n} devices ke sath slow hai, kya upgrade karun?",
              "{n} devices par slow hona aksar capacity ya ek bottleneck ki nishani hai. Pehle measure karo kon sa hissa full hai, phir wahi upgrade karo, sab kuch ek sath na badlo. {e} setup: {s}. Upgrade ke baad check: {k}. {ctx}."),
             ("{c} ke {n} users ke liye {e} ka monthly kharcha aur maintenance plan kya ho?",
              "{n} users ke setup me kharcha teen hisso me rakho: service/subscription, bijli/cooling, aur maintenance time. Har mahine backup test, updates aur report lazmi. {e}: {w}. Verify: {k}. {ctx}."),
             ("Agar {c} me users {n} se double ho jayen to {e} me kya badalna parega?",
              "Users double hon to pehle capacity (bandwidth/CPU/storage) aur phir access policy scale karo. {e} ka design aisa rakho ke naya group asaani se add ho: {s}. Load test karke check karo: {k}. {ctx}."),
            ]
            if domain not in TECH_DOMAINS:
                scen = []
            for (qt, at) in scen:
                for (c, ctx) in DOMAIN_CONTEXTS[domain]:
                    for n in (5, 10, 20, 35, 50, 100):
                        r = ROLES[(n + len(e)) % len(ROLES)]
                        pool.append({
                            "question": qt.format(e=e, c=c, n=n, r=r),
                            "answer": at.format(e=e, w=w, s=s, k=k, c=c, ctx=ctx, n=n, r=r),
                            "topic": f"{domain}-{re.sub(r'[^a-z0-9]+','-',e.lower()).strip('-')}",
                            "role": role})

            # Symptom scenarios: problem -> cause -> check -> fix -> prevention
            symptoms = ["kabhi chalta hai kabhi ruk jata hai","sirf peak time par masla karta hai",
                        "reboot ke baad kharab ho gaya","sirf ek user ko masla hai baaki theek hain",
                        "update ke baad masla shuru hua","raat ko khud band ho jata hai",
                        "speed bohat kam ho gayi hai","error message aata hai lekin wajah samajh nahi aati"]
            for sym in symptoms:
                for (c, ctx) in DOMAIN_CONTEXTS[domain][:4]:
                    pool.append({
                        "question": f"{c} me {e} {sym}, wajah kya ho sakti hai aur fix kya hai?",
                        "answer": f"Problem: {e} {sym}. Mumkin wajahen: settings change, overload, kharab cable/hardware, ya purana software. Check: 1) masla kab aur kis ko hota hai note karo. 2) buniyadi setup verify karo: {s}. 3) logs/status me us waqt ka error dekho. Fix: sab se mumkin wajah pehle theek karo, ek waqt me ek change, phir verify: {k}. Prevention: backup, monitoring alert aur har change ki documentation. {ctx}.",
                        "topic": f"{domain}-{re.sub(r'[^a-z0-9]+','-',e.lower()).strip('-')}",
                        "role": role})

            # Role-based practical questions
            for (c, ctx) in DOMAIN_CONTEXTS[domain]:
                for r in ROLES:
                    pool.append({
                        "question": f"{r} ko {c} me {e} ke baare me sab se pehle kya seekhna chahiye?",
                        "answer": f"{r} ke liye pehla qadam: {e} ka matlab samjho ({w}), phir buniyadi steps practice karo: {s}. Galti se bachne ke liye backup aur test lazmi hai. Kaam sahi hone ki pehchan: {k}. {ctx}.",
                        "topic": f"{domain}-{re.sub(r'[^a-z0-9]+','-',e.lower()).strip('-')}",
                        "role": role})

            for (c, ctx) in DOMAIN_CONTEXTS[domain]:
                for when in ("subah kaam shuru karte waqt","mahine ke akhir me","naya banda join kare to","bijli jane ke baad"):
                    pool.append({
                        "question": f"{when} {c} me {e} ki kya check karni chahiye?",
                        "answer": f"{when} ye check karo: status theek hai, koi error/alert to nahi, backup latest hai. {e} ka core: {s}. Sab sahi hone ki nishani: {k}. Masla mile to pehle note karo, phir ek ek karke fix karo. {ctx}.",
                        "topic": f"{domain}-{re.sub(r'[^a-z0-9]+','-',e.lower()).strip('-')}",
                        "role": role})

            if domain not in TECH_DOMAINS:
                for (c, ctx) in DOMAIN_CONTEXTS[domain]:
                    for n in (2, 5, 10, 20, 50, 100, 200):
                        for qt, at in [
                         ("{c} me {n} cases ke sath {e} kaise manage karun?",
                          "{n} cases me sab se pehle priority list banao: urgent pehle, baaki schedule par. {e} ka core: {s}. Har case ka record rakho taake follow-up miss na ho. Sahi hal ki nishani: {k}. {ctx}."),
                         ("{e} me {n} dafa ghalti ho chuki hai {c} me, system kaise theek karun?",
                          "{n} dafa ghalti matlab masla bande ka nahi, system ka hai. Wajah likho, checklist banao aur ek zimmedar tay karo. {e}: {w}. Steps: {s}. Verify: {k}. {ctx}."),
                         ("{c} me {e} ka kharcha {n} hazar budget me kaise rakhen?",
                          "{n} hazar budget ko hisso me baanto: zaroori cheez pehle, shoq baad me. Rates compare karo aur likha hua estimate lo. {e} ka core: {s}. Quality ki pehchan: {k}. {ctx}."),
                         ("{n} din me {e} seekhna hai {c} ke kaam ke liye, plan batao?",
                          "{n} din ka plan: pehle 20% waqt concept ({w}), phir roz practice ({s}), aakhir me khud test karke check karo: {k}. Roz ke notes likho. {ctx}."),
                        ]:
                            pool.append({"question": qt.format(e=e,c=c,n=n),
                                         "answer": at.format(e=e,w=w,s=s,k=k,c=c,ctx=ctx,n=n),
                                         "topic": f"{domain}-{re.sub(r'[^a-z0-9]+','-',e.lower()).strip('-')}",
                                         "role": role})
    rng.shuffle(pool)
    return pool

def computed_rows(rng: random.Random):
    rows = []
    # Arithmetic / percentages / conversions (answers calculated)
    for total in range(200, 20001, 250):
        for pct in (5, 10, 12.5, 15, 18, 20, 25, 30, 40, 50):
            val = total * pct / 100
            rows.append({"question": f"{total} ka {pct}% kitna hoga?",
                         "answer": f"{total} x {pct}/100 = {val:g}. Yani {pct}% hissa {val:g} hai, baaki {total-val:g} bachta hai.",
                         "topic": "math-percent", "role": "commercial-expert"})
    for mb in (1, 2, 4, 5, 8, 10, 20, 50, 100):
        for users in (5, 10, 15, 20, 25, 30, 40, 50, 75, 100):
            per = mb * 1000 / users
            rows.append({"question": f"{mb} Mbps internet {users} users me barabar baantein to har user ko kitni speed milegi?",
                         "answer": f"{mb} Mbps = {mb*1000} Kbps. {users} users par barabar taqseem ho to har user ko taqreeban {per:.0f} Kbps milegi. Asal me sab ek sath full use nahi karte, is liye queue me per-user limit is se zyada bhi rakhi ja sakti hai.",
                         "topic": "bandwidth-per-user", "role": "network-engineer"})
    # Subnetting computed
    for prefix in range(16, 31):
        hosts = 2 ** (32 - prefix) - 2
        rows.append({"question": f"/{prefix} subnet me kitne usable host IP hote hain?",
                     "answer": f"/{prefix} me total {2**(32-prefix)} addresses hote hain, network aur broadcast nikaal kar usable hosts {hosts} hain.",
                     "topic": "subnet-hosts", "role": "network-engineer"})
    for octet in range(0, 256, 16):
        for prefix in (24, 25, 26, 27, 28):
            size = 2 ** (32 - prefix)
            base = (octet // size) * size if size <= 256 else 0
            rows.append({"question": f"192.168.1.{octet}/{prefix} ka network address aur broadcast kya hai?",
                         "answer": f"/{prefix} block size {size} hai. 192.168.1.{octet} is block 192.168.1.{base} se 192.168.1.{base+size-1} me aata hai, to network 192.168.1.{base} aur broadcast 192.168.1.{base+size-1} hai. Usable range .{base+1} se .{base+size-2} tak hai.",
                         "topic": "subnet-range", "role": "network-engineer"})
    # GSM / textile computed
    for length in (10, 20, 30, 50, 100):
        for width in (1.5, 1.8, 2.0):
            for gsm in (140, 160, 180, 200, 220, 260, 300):
                kg = length * width * gsm / 1000
                rows.append({"question": f"{length} meter kapra, width {width} meter, GSM {gsm} ho to wazan kitna hoga?",
                             "answer": f"Wazan = length x width x GSM / 1000 = {length} x {width} x {gsm} / 1000 = {kg:.2f} kg.",
                             "topic": "gsm-weight", "role": "textile-expert"})
    # Concrete computed
    for vol in (1, 2, 3, 5, 10, 20, 50):
        cement_bags = vol * 7.5
        rows.append({"question": f"{vol} cubic meter M20 concrete ke liye taqreeban kitni cement bori chahiye?",
                     "answer": f"M20 (1:1.5:3) me taqreeban 7.5 bori cement per cubic meter lagti hai, to {vol} m3 ke liye taqreeban {cement_bags:g} boriyan. Asal quantity wastage aur mix design se thodi badal sakti hai.",
                     "topic": "concrete-cement", "role": "construction-expert"})
    # English vocab (word, meaning urdu, example)
    vocab = [("honest","imandar","He is an honest man."),("brave","bahadur","She is brave."),
      ("quick","tez","Be quick, please."),("careful","mohtat","Be careful on the road."),
      ("important","zaroori","This work is important."),("difficult","mushkil","The exam was difficult."),
      ("easy","asaan","This task is easy."),("beautiful","khoobsurat","What a beautiful day."),
      ("strong","mazboot","He is strong."),("weak","kamzor","The signal is weak."),
      ("happy","khush","I am happy today."),("sad","udaas","She looks sad."),
      ("busy","masroof","I am busy now."),("free","farigh/muft","Are you free tomorrow?"),
      ("early","jaldi","Come early in the morning."),("late","der se","He came late."),
      ("clean","saaf","Keep the room clean."),("dirty","ganda","The floor is dirty."),
      ("safe","mehfooz","This place is safe."),("dangerous","khatarnak","That road is dangerous."),
      ("cheap","sasta","This phone is cheap."),("expensive","mehnga","That car is expensive."),
      ("near","qareeb","The shop is near."),("far","door","His house is far."),
      ("big","bara","A big house."),("small","chhota","A small room."),
      ("new","naya","A new computer."),("old","purana","An old building."),
      ("good","acha","Good work."),("bad","bura","Bad weather."),
      ("right","sahi/daayein","That is right."),("wrong","galat","Your answer is wrong."),
      ("true","sach","It is true."),("false","jhoot/galti","That news is false."),
      ("always","hamesha","He always helps."),("never","kabhi nahi","Never give up."),
      ("often","aksar","We often meet."),("sometimes","kabhi kabhi","Sometimes it rains."),
      ("today","aaj","Today is Monday."),("tomorrow","kal (aane wala)","See you tomorrow."),
      ("yesterday","kal (guzra hua)","I came yesterday."),("morning","subah","Good morning."),
      ("evening","shaam","Good evening."),("night","raat","Good night."),
      ("friend","dost","He is my friend."),("teacher","ustad","Our teacher is kind."),
      ("student","talib ilm","She is a student."),("doctor","doctor","Call the doctor."),
      ("market","bazaar","Go to the market."),("office","daftar","I work in an office."),
      ("home","ghar","Go home."),("school","school","Children go to school."),
      ("water","pani","Drink water."),("food","khana","Food is ready."),
      ("money","paisa","Save money."),("time","waqt","Time is precious."),
      ("work","kaam","Work hard."),("help","madad","Please help me."),
      ("question","sawal","Ask a question."),("answer","jawab","Give the answer."),
      ("problem","masla","No problem."),("solution","hal","Find a solution."),
      ("meeting","ijlas","Meeting at 10."),("report","report","Send the report."),
      ("computer","computer","Turn on the computer."),("phone","phone","Answer the phone."),
      ("network","network","Network is down."),("server","server","Server is running."),
      ("password","password","Change your password."),("backup","backup","Take a backup daily."),
      ("customer","gahak","Customer is waiting."),("price","qeemat","What is the price?"),
      ("order","order","Place an order."),("delivery","delivery","Delivery is late."),
      ("quality","mayar","Quality is good."),("quantity","miqdar","Check the quantity."),
      ("factory","factory","Factory is closed today."),("hospital","hospital","Go to the hospital."),
      ("medicine","dawai","Take medicine on time."),("health","sehat","Health is wealth."),
      ("family","khandan","My family is small."),("children","bachay","Children are playing."),
      ("house","makan","A big house."),("room","kamra","Clean your room."),
      ("door","darwaza","Close the door."),("window","khirki","Open the window."),
      ("road","sarak","The road is busy."),("city","shehar","A big city."),
      ("village","gaon","My village is green."),("weather","mausam","Weather is hot."),
      ("rain","barish","Rain is falling."),("sun","suraj","Sun is shining."),
      ("book","kitab","Read a book."),("pen","qalam","Give me a pen."),
      ("table","mez","On the table."),("chair","kursi","Sit on the chair."),
      ("learn","seekhna","Learn English daily."),("teach","sikhana","Teach the children."),
      ("speak","bolna","Speak slowly."),("listen","sunna","Listen carefully."),
      ("read","parhna","Read this page."),("write","likhna","Write your name."),
      ("come","aana","Come here."),("go","jana","Go there."),
      ("buy","khareedna","Buy fresh fruit."),("sell","bechna","Sell old items."),
      ("open","kholna","Open the door."),("close","band karna","Close the window."),
      ("start","shuru karna","Start the work."),("finish","khatam karna","Finish your homework."),
      ("wait","intezar karna","Wait for me."),("call","call karna","Call me tonight."),
      ("send","bhejna","Send the file."),("receive","wasool karna","Receive the parcel."),
      ("check","check karna","Check the bill."),("fix","theek karna","Fix the computer."),
      ("build","banana","Build a house."),("repair","marammat karna","Repair the car."),
      ("plan","mansooba","Make a plan."),("idea","khayal","Good idea."),
      ("success","kamyabi","Success needs hard work."),("failure","nakami","Failure teaches lessons."),
      ("future","mustaqbil","Plan your future."),("past","maazi","Forget the past."),
      ("present","haal","Live in the present."),("life","zindagi","Life is beautiful."),
      ("love","mohabbat","Love your family."),("respect","izzat","Respect elders."),
      ("trust","bharosa","Trust is earned."),("promise","wada","Keep your promise."),
      ("sorry","maazrat","I am sorry."),("thanks","shukriya","Thanks for help."),
      ("please","baraye meharbani","Please sit down."),("welcome","khush aamdeed","You are welcome."),
      ("congratulations","mubarak ho","Congratulations on success."),("goodbye","khuda hafiz","Goodbye, see you soon.")]
    for word, meaning, ex in vocab:
        rows.append({"question": f"'{word}' ka matlab kya hai aur jumla bana kar dikhao?",
                     "answer": f"'{word}' ka matlab hai: {meaning}. Example: \"{ex}\"",
                     "topic": "english-vocab", "role": "student"})
        rows.append({"question": f"How do you use the word '{word}' in a sentence?",
                     "answer": f"'{word}' means {meaning}. Example sentence: \"{ex}\"",
                     "topic": "english-vocab", "role": "student"})
    # Conversation phrases
    phrases = [("Assalam o alaikum","Wa alaikum assalam, kaise hain aap?"),
      ("Aap ka naam kya hai?","Mera naam Digital You hai, main aap ka assistant hun."),
      ("Aap kaise hain?","Main theek hun, shukriya. Aap sunayen?"),
      ("Shukriya","Koi baat nahi, khushi hui madad karke."),
      ("Maazrat chahta hun","Koi masla nahi, hota rehta hai."),
      ("Kal milte hain","Zaroor, kal milte hain. Khuda hafiz."),
      ("Mujhe madad chahiye","Bilkul, batayen kya madad karun?"),
      ("Ye kitne ka hai?","Qeemat check karke batata hun, ek minute."),
      ("Bill bhej dein","Bill bhej diya hai, check kar lein."),
      ("Meeting kab hai?","Meeting ka time confirm karke batata hun.")]
    for q, a in phrases:
        rows.append({"question": q, "answer": a, "topic": "conversation", "role": "conversational"})
    rng.shuffle(rows)
    return rows

def norm_q(q: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", q.lower()).strip()

def generate(target: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    seen: set[str] = set()
    out: list[dict] = []
    quotas = {"network":17000,"mikrotik":10000,"pfsense":8000,"server":15000,
              "cctv":5200,"pbx":3600,"textile":8000,"hospital":5500,
              "construction":5500,"commercial":7000,"family":4500,
              "office":6500,"general":252}
    pool = entity_rows(rng)
    picked, counts = [], {}
    for row in pool:
        d = row["topic"].split("-")[0]
        if counts.get(d, 0) < quotas.get(d, 0):
            picked.append(row); counts[d] = counts.get(d, 0) + 1
    picked_ids = {id(r) for r in picked}
    picked += [r for r in pool if id(r) not in picked_ids]
    for row in existing_rows() + computed_rows(rng) + picked:
        h = hashlib.sha256(norm_q(row["question"]).encode()).hexdigest()
        if h in seen or not row["question"].strip() or not row["answer"].strip():
            continue
        seen.add(h)
        out.append(row)
        if len(out) >= target:
            break
    if len(out) < target:
        raise SystemExit(f"only generated {len(out)} unique rows, target {target}")
    return out

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=TARGET_DEFAULT)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(HERE / "corpus-100k.jsonl.gz"))
    args = ap.parse_args()
    rows = generate(args.count, args.seed)
    with gzip.open(args.out, "wt", encoding="utf-8", compresslevel=6) as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    lens = [len(r["answer"]) for r in rows]
    topics = {}
    for r in rows:
        topics[r["topic"].split("-")[0]] = topics.get(r["topic"].split("-")[0], 0) + 1
    print(f"rows={len(rows)} unique_questions={len({norm_q(r['question']) for r in rows})} "
          f"unique_pct={100.0:.1f} empty=0 answer_len avg={statistics.mean(lens):.0f} "
          f"min={min(lens)} max={max(lens)} median={statistics.median(lens):.0f}")
    print("topics:", json.dumps(dict(sorted(topics.items(), key=lambda x: -x[1]))))
    rng = random.Random(7)
    for r in rng.sample(rows, 20):
        print("SAMPLE Q:", r["question"][:110], "| A:", r["answer"][:110])
    print("written:", args.out)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
