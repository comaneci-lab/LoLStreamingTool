import csv
import sys
import pathlib
from pathlib import Path

def get_base_path():
    if getattr(sys, 'frozen', False):
        return pathlib.Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent))
    else:
        return pathlib.Path(__file__).resolve().parent.parent

class ChartDisplayManager:
    def __init__(self):
        print("チャート表示マネージャー初期化", flush=True)
        # 固定値
        self.game_scene_name = 'LoL_game'
        self.chart_id_name = 'chart'
        self.frame_id_name = 'chart_frame'

        # 変数初期化
        self.chart = []
        self.text_prev = ""
        return
    
    async def onSetup(self):
        add_settings = {
            ('LoL_chart', 'game_scene_name', 'LoL_game'),
            ('LoL_chart', 'chart_id_name', 'chart'),
            ('LoL_chart', 'frame_id_name', 'chart_frame'),
            ('LoL_chart', 'chart_path', 'env/chart.csv'),
        }
        return add_settings

    async def initialize(self,obsadpt,settings):
        print("chartdisplay初期化",flush=True)


        self.game_scene_name    = settings['game_scene_name']
        self.chart_id_name      = settings['chart_id_name']
        self.frame_id_name      = settings['frame_id_name']
        self.chart_path         = settings['chart_path']

        # チャート非表示
        print("チャートのアイテムIDを取得",flush=True)
        self.chart_item_id        = obsadpt.GetObsItemId(self.game_scene_name,self.chart_id_name)
        self.frame_item_id        = obsadpt.GetObsItemId(self.game_scene_name,self.frame_id_name)
        #self.chart_supp_item_id   = obsadpt.GetObsItemId(self.game_scene_name,self.chart_supplement_id_name)

        # CSVファイル読み込み
        print("チャートの読み込み", flush=True)
        base_path = get_base_path()
        chart_file = base_path / self.chart_path
        with open(chart_file, newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                self.chart.append({
                    'text': row['text'],
                    'supplement': row['supplement'],
                    'start': float(row['startsec']),
                    'end': float(row['startsec']) + float(row['durationsec'])
                })
        return


    async def onLoop(self,obsadpt, lolapi,current_game_state,current_player_data):

        text_context =""
        displaying = False

        game_time = lolapi.GetGameDate()

        # chart表示
        for item in self.chart:
            # 試合時間が範囲内かチェック
            if item['start'] <= game_time <= item['end']:
                # チャート更新する
                displaying = True
                # 該当するテキストを編集
                # 複数ヒットした場合は上書き
                text_context = item['text']
                # text_supp_context = item['supplement']

                
        # チャートが変更された場合、OBSに送信
        if displaying == True:
            # チャートが前回と変更があれば更新する
            if text_context != self.text_prev:
                # OBSのテキストを更新
                obsadpt.SetInputSettings(self.chart_id_name,{"text":text_context})
                #obsadpt.SetInputSettings(self.chart_supplement_id_name,{"text":text_supp_context})
                # OBSのテキストを表示
                obsadpt.SetSceneItemEnabled(self.game_scene_name,self.chart_item_id,True)
                obsadpt.SetSceneItemEnabled(self.game_scene_name,self.frame_item_id,True)
                #obsadpt.SetSceneItemEnabled(self.game_scene_name,self.chart_supp_item_id,True)
                self.text_prev = text_context
        else:
            # チャートが表示されていない場合、非表示にする
            obsadpt.SetSceneItemEnabled(self.game_scene_name,self.chart_item_id,False)
            obsadpt.SetSceneItemEnabled(self.game_scene_name,self.frame_item_id,False)
            self.text_prev = ""

    async def onEnd(self,obsadpt, lolapi,current_game_state,current_player_data):
        print("chartdisplay終了",flush=True)
        obsadpt.SetSceneItemEnabled(self.game_scene_name,self.chart_item_id,False)
        obsadpt.SetSceneItemEnabled(self.game_scene_name,self.frame_item_id,False)

    async def onClose(self,obsadpt, lolapi,current_game_state,current_player_data):
        return await self.onEnd(obsadpt, lolapi,current_game_state,current_player_data)

