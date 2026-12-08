import obsws_python as obsws
#from obsws_python import obsws, requests as obs_req
import logging
import asyncio

class OBSAdpter:
    def __init__(self, host, port, password):
        # OBSに接続
        self.host       = host
        self.port       = port
        self.password   = password
        self.all_item_id = {}
        
    def connect(self):
        try:
            self.ws = obsws.ReqClient(host=self.host, port=self.port, password=self.password)
            print("OBSに接続しました！",flush=True)
        except Exception as e:
            logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
            print(f"OBSへの接続に失敗しました: {e}",flush=True)
            self.ws = None
        

    def disconnect(self):
        try:
            self.ws.disconnect()
        except Exception as e:
            logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
            print(f"OBSの切断に失敗しました: {e}",flush=True)   

    def deleteSceneItem(self,scene_name, scene_item_id):
        try:
            self.ws.base_client.req("RemoveSceneItem",
                {
                    "sceneName":scene_name,
                    "sceneItemId":scene_item_id
                }
            )
            self.all_item_id.pop(scene_name, None)
            return True
        except Exception as e:
            logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
            print(f"シーンアイテムの削除に失敗しました: {e}",flush=True)
            return False
        

    def ClipReplay(self,game_scene_name,clip_item_id,movie_file_path,clip_input_name='clip'):
        try:
            # ファイルパスをフォワードスラッシュに統一（OBS互換性向上）
            normalized_path = movie_file_path.replace('\\', '/')
            
            print(f"ClipReplay: inputName={clip_input_name}, filePath={normalized_path}", flush=True)
            
            response = self.ws.base_client.req(
                "SetInputSettings",
                {
                    "inputName": clip_input_name,
                    "inputSettings": {
                        "local_file": normalized_path
                    },
                    "overlay": True
                }
            )
            
            print(f"SetInputSettings response: {response}", flush=True)
            self.SetSceneItemEnabled(game_scene_name, clip_item_id, True)
        except Exception as e:
            logging.error("クリップ再生エラー", exc_info=True)
            print(f"クリップ再生に失敗しました: {e}", flush=True)

    async def SaveReplay(self):
        try:
            res = self.ws.base_client.req(
                "SaveReplayBuffer"
                )
            return True
        except Exception as e:
            logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
            print(f"録画の保存に失敗しました: {e}",flush=True)
            return False

    async def DelayedSave(self, clip_delay):
        await asyncio.sleep(clip_delay)
        return await self.SaveReplay()

    # OBSWebsocketのアイテムIDを取得する関数
    # scene_name: シーン名, source_name: ソース名
    def GetObsItemId(self,scene_name, source_name):
        try:
            if scene_name not in self.all_item_id:
                self.all_item_id[scene_name] = self.GetAllSceneItems(scene_name)
            
            item_id = next(
                (item["sceneItemId"] for item in self.all_item_id[scene_name] if item["sourceName"] == source_name)
                ,None
            )

            # all_item_idに存在しない場合、再取得を試みる
            if item_id is None:
                item_id = self.ws.base_client.req(
                    "GetSceneItemId",
                    {
                        "sceneName": scene_name,
                        "sourceName": source_name
                    }
                )
                # OBS上にアイテムが存在するか確認
                if item_id["requestStatus"]["result"]:
                    item_id = item_id["responseData"]['sceneItemId']
                else:
                    item_id = None
            
            return item_id

        except Exception as e:
            logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
            print(f"SceneItemID({source_name})の取得に失敗しました。{e}")

    # OBSWebsocketのアイテムを有効化する関数
    def SetSceneItemEnabled(self,scene_name, item_id, enabled):
        self.ws.base_client.req(
            "SetSceneItemEnabled",
            {
                "sceneName": scene_name,    # シーン名を指定
                "sceneItemId": item_id,  # ソース名を指定
                "sceneItemEnabled": enabled
            }
        )

    def SetInputSettings(self,input_name, settings):
        self.ws.base_client.req("SetInputSettings",
                        {"inputName":input_name,
                            "inputSettings":settings,
                            "overlay":True
                            }
                    )


    def StartRecord(self):

        try:
            self.ws.base_client.req("StartRecord")
            #print("録画を開始しました。",flush=True)
        except Exception as e:
            logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
            #print(f"録画の開始に失敗しました: {e}",flush=True)

    def StopRecord(self):
        record_status = self.ws.base_client.req("GetRecordStatus")
        if not record_status["responseData"]["outputActive"]:
            raise RuntimeError("録画は既に停止しています。")
        result = self.ws.base_client.req("StopRecord")
        if not result["requestStatus"]["result"]:
            raise RuntimeError(f"録画の停止に失敗しました: {result['requestStatus']}")
        print("録画を停止しました。", flush=True)
        return result["responseData"]["outputPath"]
    
    def StartReplayBuffer(self):
        # OBSリプレイバッファ状態の取得
        replay_status = self.ws.base_client.req(
            "GetReplayBufferStatus"
            )
        
        if replay_status['responseData']['outputActive']:
            print("リプレイバッファは既に開始しています。",flush=True)
        else:
            try:
                replay_status = self.ws.base_client.req(
                    "StartReplayBuffer"
                    )
                print("リプレイバッファを開始しました。",flush=True)
            except Exception as e:
                logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
                print(f"リプレイバッファの開始に失敗しました: {e}",flush=True)


    def StopReplayBuffer(self):
        # OBSリプレイバッファ状態の取得
        replay_status = self.ws.base_client.req(
            "GetReplayBufferStatus"
            )

        if replay_status['responseData']['outputActive']:
            try:
                replay_status = self.ws.base_client.req(
                    "StopReplayBuffer"
                    )
                print("リプレイバッファを停止しました。",flush=True)
            except Exception as e:
                logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
                print(f"リプレイバッファの停止に失敗しました: {e}",flush=True)
        else:
            print("リプレイバッファは既に停止しています。",flush=True)


    def GetReplayFileName(self):
        try:
            res = self.ws.base_client.req(
                "GetLastReplayBufferReplay"
                )
            #print(f"リプレイファイル名を取得しました: {res}",flush=True)
            return res["responseData"]["savedReplayPath"] 
        except Exception as e:
            logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
            print(f"リプレイファイル名の取得に失敗しました: {e}",flush=True)
            return ""

    def GetAllSceneItems(self, scene_name):
        try:
            # シーン直下のアイテムを取得
            scene_items = self.ws.base_client.req(
                "GetSceneItemList",
                {"sceneName": scene_name})
            
            all_items = scene_items["responseData"]["sceneItems"]

            # # グループIDとsourceNameを抽出
            # group_sources = [
            #     (item['sceneItemId'], item['sourceName'])
            #     for item in scene_items
            #     if item.get('isGroup') and item.get('sourceType') == 'OBS_SOURCE_TYPE_SCENE'
            # ]

            # # グループの中身を取得（sourceNameをシーン名として使う）
            # group_items = []
            # for gid, group_scene_name in group_sources:
            #     try:
            #         sub_items = self.ws.call(obs_req.GetGroupSceneItemList(sceneName=group_scene_name)).getSceneItems()
            #         group_items.extend(sub_items)
            #     except Exception as e:
            #         print(f"グループ '{group_scene_name}' の中身取得に失敗: {e}")

            # すべてのアイテムを合体
            # all_items = scene_items + group_items
            return all_items
        
        except Exception as e:
            print(f"シーンアイテムの取得に失敗しました: {e}", flush=True)
            return []
    
    def DeleteSceneItemsByPrefix(self, scene_name, prefix):
        """
        指定された scene_name 内のシーンアイテムを走査し、
        sourceName が prefix で始まるアイテムを削除する。
        戻り値: 削除したアイテムのリスト [(scene_name, sourceName, sceneItemId), ...]
        """
        deleted = []
        try:
            items = self.GetAllSceneItems(scene_name)
            for item in items:
                src = item.get('sourceName', '')
                item_id = item.get('sceneItemId')
                if not src or item_id is None:
                    continue
                if src.startswith(prefix):
                    try:
                        if self.deleteSceneItem(scene_name, item_id):
                            deleted.append((scene_name, src, item_id))
                    except Exception as ex:
                        logging.error("シーンアイテムの削除に失敗しました", exc_info=True)
                        print(f"削除失敗: {scene_name} / {src} ({item_id}): {ex}", flush=True)

            print(f"DeleteSceneItemsByPrefix: 削除完了 {len(deleted)} 件 (scene='{scene_name}', prefix='{prefix}')", flush=True)
            return deleted
        except Exception as e:
            logging.error("DeleteSceneItemsByPrefix でエラー", exc_info=True)
            print(f"DeleteSceneItemsByPrefix に失敗しました: {e}", flush=True)
            return deleted

    def GetRecordStatus(self):
        try:
            return self.ws.base_client.req("GetRecordStatus")
        except Exception as e:
            logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
            print(f"録画状態の取得に失敗しました: {e}",flush=True)
            return None
    
    def CreateSceneItem(self, scene_name, source_name,source_kind,settings):
        try:
            response = self.ws.base_client.req(
                "CreateInput",
                    {"sceneName":scene_name,
                    "inputName":source_name,
                    "inputKind":source_kind,
                    "inputSettings":settings,
                    "sceneItemEnabled":True
                    }
                )
            self.all_item_id.pop(scene_name, None)
            return response
        except Exception as e:
            logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
            print(f"シーンアイテムの作成に失敗しました: {e}",flush=True)
            return None
    
    def SetSceneItemTransform(self,scene_name, item_id, settings):
        try:
            self.ws.base_client.req(
                "SetSceneItemTransform",
                {
                "sceneName":scene_name,
                "sceneItemId":item_id,
                "sceneItemTransform":settings
                }
            )
        except Exception as e:
            logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
            print(f"シーンアイテムの変換設定に失敗しました: {e}",flush=True)